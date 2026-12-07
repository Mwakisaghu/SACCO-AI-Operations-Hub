"""Runs agent AI tasks with guardrails and records every call (D-063 to D-068).

Flow: availability check -> read-only context -> provider -> schema validation -> id scrubbing ->
stored in ai_analyses -> audited. Every failure is an ordinary result: the rest of the application
does not depend on AI.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFound, ServiceUnavailable
from app.db.session import SessionLocal
from app.platform.ai.anthropic_provider import AnthropicProvider
from app.platform.ai.guardrails import COMMON_RULES, inline_schema, scrub_ids
from app.platform.ai.provider import (
    AIProvider,
    AIRequest,
    AIUnavailable,
    DisabledProvider,
)
from app.platform.ai.tasks import AIContext, AITask
from app.platform.models import AIAnalysis
from app.platform.services.agent_service import AgentService
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext
from app.platform.services.settings_service import SettingsService

ORG_SWITCH = "ai.enabled"
_override: AIProvider | None = None


def set_provider_override(provider: AIProvider | None) -> None:
    """Tests (and future alternative providers) install a provider here."""
    global _override
    _override = provider


def get_provider() -> AIProvider:
    if _override is not None:
        return _override
    s = get_settings()
    if not s.ai_enabled or not s.anthropic_api_key:
        return DisabledProvider()
    return AnthropicProvider(s.anthropic_api_key, s.ai_model, s.ai_timeout_seconds)


def find_task(agent_code: str, task_code: str):
    from app.agents.registry import get_agent

    agent = get_agent(agent_code)
    task = agent.ai_tasks.get(task_code) if agent else None
    if task is None:
        raise NotFound("Unknown AI task")
    return agent, task


def _truthy(v) -> bool:
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "on")


class AIService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    def availability(self) -> tuple[bool, str | None]:
        provider = get_provider()
        if isinstance(provider, DisabledProvider):
            return False, provider.reason
        if not _truthy(SettingsService(self.db).value(self.ctx.organisation_id, ORG_SWITCH)):
            return False, "AI assistance is switched off for this organisation (Settings → AI assistance)."
        return True, None

    def status(self) -> dict:
        from app.agents.registry import all_agents

        ok, reason = self.availability()
        provider = get_provider()
        enabled = AgentService(self.db).enabled_codes(self.ctx.organisation_id)
        return {"available": ok, "reason": reason, "provider": provider.name, "model": provider.model,
                "tasks": [{"agent": a.code, "code": t.code, "title": t.title, "description": t.description,
                           "subject_type": t.subject_type}
                          for a in all_agents() if a.code in enabled for t in a.ai_tasks.values()]}

    def _context(self, task: AITask, subject_id: uuid.UUID) -> AIContext:
        # A separate session in a READ ONLY transaction: the builder cannot write, by construction.
        with SessionLocal() as ro:
            ro.execute(text("SET TRANSACTION READ ONLY"))
            try:
                return task.build_context(ro, self.ctx.organisation_id, subject_id)
            finally:
                ro.rollback()

    def run(self, agent_code: str, task_code: str, subject_id: uuid.UUID) -> AIAnalysis:
        agent, task = find_task(agent_code, task_code)
        if not AgentService(self.db).is_enabled(self.ctx.organisation_id, agent.code):
            raise NotFound("Unknown AI task")
        ok, reason = self.availability()
        if not ok:
            raise ServiceUnavailable(reason)
        context = self._context(task, subject_id)  # NotFound if the subject is not in this organisation
        payload = json.dumps(context.data, sort_keys=True, default=str, ensure_ascii=False)
        provider = get_provider()
        request = AIRequest(system=f"{COMMON_RULES}\n\n{task.system_prompt}",
                            user_content=f"{task.instructions}\n\nCONTEXT (JSON):\n{payload}",
                            output_name=task.code, output_description=task.description,
                            output_schema=inline_schema(task.output_model),
                            max_tokens=get_settings().ai_max_output_tokens,
                            metadata={"agent": agent.code, "task": task.code})
        row = AIAnalysis(organisation_id=self.ctx.organisation_id, agent_code=agent.code, task_code=task.code,
                         subject_type=task.subject_type, subject_id=subject_id, provider=provider.name,
                         model=provider.model, context=json.loads(payload),
                         context_sha256=hashlib.sha256(payload.encode()).hexdigest(), warnings=[],
                         created_by=self.ctx.actor.user_id)
        t0 = time.monotonic()
        try:
            response = provider.complete(request)
            answer = task.output_model.model_validate(response.data).model_dump(mode="json")
            answer, warnings = scrub_ids(answer, context.allowed_ids, task.id_fields)
            if task.post_validate:
                answer, more = task.post_validate(answer, context)
                warnings += more
            row.status, row.output, row.warnings = "completed", answer, warnings
            row.model = response.model or provider.model
            row.input_tokens, row.output_tokens = response.input_tokens, response.output_tokens
        except AIUnavailable as exc:
            row.status, row.error = "failed", exc.reason
        except ValidationError:
            row.status, row.error = "failed", "The AI answer did not have the expected structure. Try again."
        row.duration_ms = int((time.monotonic() - t0) * 1000)
        self.db.add(row)
        self.db.flush()
        AuditService(self.db).record("ai.analysis", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                                     entity_type=task.subject_type, entity_id=subject_id,
                                     details={"agent": agent.code, "task": task.code, "status": row.status,
                                              "analysis_id": str(row.id), "model": row.model,
                                              "context_sha256": row.context_sha256})
        self.db.commit()
        return row

    def history(self, subject_type: str, subject_id: uuid.UUID, limit: int = 20) -> list[AIAnalysis]:
        return list(self.db.scalars(
            select(AIAnalysis).where(AIAnalysis.organisation_id == self.ctx.organisation_id,
                                     AIAnalysis.subject_type == subject_type, AIAnalysis.subject_id == subject_id)
            .order_by(AIAnalysis.created_at.desc()).limit(limit)))


def labels_for(analysis: AIAnalysis) -> dict[str, str]:
    """Human labels for cited ids, derived from the stored context (exactly what the model saw)."""
    labels: dict[str, str] = {}

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("id"), str) and ("amount" in node or "reference" in node):
                parts = [node.get("date"), node.get("reference") or node.get("description"), node.get("amount")]
                labels[node["id"]] = " · ".join(str(p) for p in parts if p not in (None, ""))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(analysis.context or {})
    return labels
