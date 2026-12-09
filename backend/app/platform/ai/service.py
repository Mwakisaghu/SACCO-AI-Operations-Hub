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
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import DomainError, NotFound, ServiceUnavailable, ValidationFailed
from app.db.session import SessionLocal
from app.platform.ai.anthropic_provider import AnthropicProvider
from app.platform.ai.guardrails import (
    COMMON_RULES,
    amounts_in_context,
    check_amounts,
    inline_schema,
    scrub_ids,
)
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
TOKEN_LIMIT = "ai.monthly_token_limit"
MAX_QUESTION = 1000
MAX_TURNS = 5          # earlier turns of a conversation sent with a new question
_override: AIProvider | None = None


def set_provider_override(provider: AIProvider | None) -> None:
    """Tests (and future alternative providers) install a provider here."""
    global _override
    _override = provider


def provider_override() -> AIProvider | None:
    """The provider installed by set_provider_override (tests), if any."""
    return _override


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


def _dump(data: dict) -> str:
    return json.dumps(data, sort_keys=True, default=str, ensure_ascii=False)


def _sha(payload: str) -> str:
    return hashlib.sha256(payload.encode()).hexdigest()


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


class AIService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    def availability(self) -> tuple[bool, str | None]:
        provider = get_provider()
        if isinstance(provider, DisabledProvider):
            return False, provider.reason
        return self.availability_for_agent()

    def availability_for_agent(self) -> tuple[bool, str | None]:
        """The organisation's AI switch and monthly token limit, for agents with their own connection (D-115)."""
        settings = SettingsService(self.db)
        if not _truthy(settings.value(self.ctx.organisation_id, ORG_SWITCH)):
            return False, "AI assistance is switched off for this organisation (Settings → AI assistance)."
        limit = int(settings.value(self.ctx.organisation_id, TOKEN_LIMIT) or 0)
        if limit and self.tokens_this_month() >= limit:
            return False, (f"This organisation has used its AI allowance for the month ({limit:,} tokens). "
                           "An administrator can raise it in Settings (ai.monthly_token_limit).")
        return True, None

    def tokens_this_month(self) -> int:
        return int(self.db.scalar(select(
            func.coalesce(func.sum(func.coalesce(AIAnalysis.input_tokens, 0)
                                   + func.coalesce(AIAnalysis.output_tokens, 0)), 0)).where(
            AIAnalysis.organisation_id == self.ctx.organisation_id,
            AIAnalysis.created_at >= month_start())) or 0)

    def status(self) -> dict:
        from app.agents.registry import all_agents

        ok, reason = self.availability()
        provider = get_provider()
        enabled = AgentService(self.db).enabled_codes(self.ctx.organisation_id)
        return {"available": ok, "reason": reason, "provider": provider.name, "model": provider.model,
                "tasks": [{"agent": a.code, "code": t.code, "title": t.title, "description": t.description,
                           "subject_type": t.subject_type, "takes_question": t.takes_question}
                          for a in all_agents() if a.code in enabled for t in a.ai_tasks.values()]}

    def _context(self, task: AITask, subject_id: uuid.UUID) -> AIContext:
        # A separate session in a READ ONLY transaction: the builder cannot write, by construction.
        with SessionLocal() as ro:
            ro.execute(text("SET TRANSACTION READ ONLY"))
            try:
                return task.build_context(ro, self.ctx.organisation_id, subject_id)
            finally:
                ro.rollback()

    def current_fingerprint(self, agent_code: str, task_code: str, subject_id: uuid.UUID) -> str | None:
        """Fingerprint of the subject as it is now; None if it no longer exists or has nothing to show."""
        _, task = find_task(agent_code, task_code)
        try:
            return _sha(_dump(self._context(task, subject_id).data))
        except DomainError:
            return None

    def _conversation(self, task: AITask, subject_id, thread_id) -> list[AIAnalysis]:
        rows = list(self.db.scalars(select(AIAnalysis).where(
            AIAnalysis.organisation_id == self.ctx.organisation_id, AIAnalysis.thread_id == thread_id,
            AIAnalysis.subject_id == subject_id, AIAnalysis.task_code == task.code)
            .order_by(AIAnalysis.created_at.desc()).limit(MAX_TURNS + 20)))
        if not rows:
            raise ValidationFailed("Unknown conversation for this item. Start a new one.")
        return [r for r in rows if r.status == "completed"][:MAX_TURNS][::-1]

    def run(self, agent_code: str, task_code: str, subject_id: uuid.UUID, question: str | None = None,
            thread_id: uuid.UUID | None = None) -> AIAnalysis:
        agent, task = find_task(agent_code, task_code)
        if not AgentService(self.db).is_enabled(self.ctx.organisation_id, agent.code):
            raise NotFound("Unknown AI task")
        question = (question or "").strip() or None
        if task.takes_question:
            if not question:
                raise ValidationFailed("Type a question first.")
            if len(question) > MAX_QUESTION:
                raise ValidationFailed(f"Questions are limited to {MAX_QUESTION} characters.")
        elif question or thread_id:
            raise ValidationFailed("This AI task does not take a question.")
        ok, reason = self.availability()
        if not ok:
            raise ServiceUnavailable(reason)
        context = self._context(task, subject_id)  # NotFound if the subject is not in this organisation
        base = _dump(context.data)
        data = context.data
        if task.takes_question:
            earlier = self._conversation(task, subject_id, thread_id) if thread_id else []
            thread_id = thread_id or uuid.uuid4()
            data = {**context.data, "question": question,
                    "earlier_in_conversation": [{"question": r.question, "answer": (r.output or {}).get("answer")}
                                                for r in earlier]}
        payload = _dump(data)
        provider = get_provider()
        request = AIRequest(system=f"{COMMON_RULES}\n\n{task.system_prompt}",
                            user_content=f"{task.instructions}\n\nCONTEXT (JSON):\n{payload}",
                            output_name=task.code, output_description=task.description,
                            output_schema=inline_schema(task.output_model),
                            max_tokens=task.max_tokens or get_settings().ai_max_output_tokens,
                            metadata={"agent": agent.code, "task": task.code})
        row = AIAnalysis(organisation_id=self.ctx.organisation_id, agent_code=agent.code, task_code=task.code,
                         subject_type=task.subject_type, subject_id=subject_id, provider=provider.name,
                         model=provider.model, context=json.loads(payload), context_sha256=_sha(payload),
                         subject_fingerprint=_sha(base), question=question, thread_id=thread_id, warnings=[],
                         created_by=self.ctx.actor.user_id)
        t0 = time.monotonic()
        try:
            response = provider.complete(request)
            row.input_tokens, row.output_tokens = response.input_tokens, response.output_tokens
            row.model = response.model or provider.model
            answer = task.output_model.model_validate(response.data).model_dump(mode="json")
            answer, warnings = scrub_ids(answer, context.allowed_ids, task.id_fields)
            if task.post_validate:
                answer, more = task.post_validate(answer, context)
                warnings += more
            if task.check_amounts:
                # Only the subject's own data counts: earlier AI answers are not a source of figures.
                warnings += check_amounts(answer, amounts_in_context(context.data))
            row.status, row.output, row.warnings = "completed", answer, warnings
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
                                              "context_sha256": row.context_sha256,
                                              **({"thread_id": str(thread_id)} if thread_id else {})})
        self.db.commit()
        return row

    def history(self, subject_type: str, subject_id: uuid.UUID, task_code: str | None = None,
                thread_id: uuid.UUID | None = None, limit: int = 20) -> list[AIAnalysis]:
        q = select(AIAnalysis).where(AIAnalysis.organisation_id == self.ctx.organisation_id,
                                     AIAnalysis.subject_type == subject_type, AIAnalysis.subject_id == subject_id)
        if task_code:
            q = q.where(AIAnalysis.task_code == task_code)
        if thread_id:
            q = q.where(AIAnalysis.thread_id == thread_id)
        return list(self.db.scalars(q.order_by(AIAnalysis.created_at.desc(), AIAnalysis.id).limit(limit)))

    def stale_map(self, rows: list[AIAnalysis]) -> dict[uuid.UUID, bool | None]:
        """For each analysis: True if its subject has changed since, None if unknown (older answers)."""
        current: dict[tuple[str, str, uuid.UUID], str | None] = {}
        out: dict[uuid.UUID, bool | None] = {}
        for r in rows:
            if not r.subject_fingerprint:
                out[r.id] = None
                continue
            key = (r.agent_code, r.task_code, r.subject_id)
            if key not in current:
                try:
                    current[key] = self.current_fingerprint(*key)
                except NotFound:  # the agent or task is gone
                    current[key] = None
            out[r.id] = current[key] != r.subject_fingerprint
        return out

    def threads(self, subject_type: str, subject_id: uuid.UUID) -> list[dict]:
        rows = self.db.scalars(select(AIAnalysis).where(
            AIAnalysis.organisation_id == self.ctx.organisation_id, AIAnalysis.subject_type == subject_type,
            AIAnalysis.subject_id == subject_id, AIAnalysis.thread_id.is_not(None))
            .order_by(AIAnalysis.created_at, AIAnalysis.id)).all()
        threads: dict[uuid.UUID, dict] = {}
        for r in rows:
            t = threads.setdefault(r.thread_id, {"thread_id": str(r.thread_id), "task": r.task_code,
                                                 "first_question": r.question, "turns": 0,
                                                 "started_at": r.created_at.isoformat()})
            t["turns"] += 1
            t["last_at"] = r.created_at.isoformat()
        return sorted(threads.values(), key=lambda t: t["last_at"], reverse=True)

    def usage(self, months: int = 6) -> dict:
        """Calls and tokens per month, per task and per person, for this organisation (D-085)."""
        from app.platform.models import User

        start = month_start()
        for _ in range(max(1, min(months, 24)) - 1):
            start = month_start(start - timedelta(days=1))
        org = AIAnalysis.organisation_id == self.ctx.organisation_id
        tokens = (func.coalesce(func.sum(AIAnalysis.input_tokens), 0),
                  func.coalesce(func.sum(AIAnalysis.output_tokens), 0))
        completed = func.count().filter(AIAnalysis.status == "completed")
        failed = func.count().filter(AIAnalysis.status == "failed")
        month = func.date_trunc("month", func.timezone("UTC", AIAnalysis.created_at))

        def rows(*group, where=()):
            return self.db.execute(select(*group, func.count(), completed, failed, *tokens)
                                   .where(org, AIAnalysis.created_at >= start, *where)
                                   .group_by(*group).order_by(*group)).all()

        def shape(r, n):
            return {"calls": r[n], "completed": r[n + 1], "failed": r[n + 2],
                    "input_tokens": int(r[n + 3]), "output_tokens": int(r[n + 4])}

        by_user = rows(AIAnalysis.created_by)
        ids = [r[0] for r in by_user if r[0]]
        users = {u.id: u.full_name for u in self.db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
        limit = int(SettingsService(self.db).value(self.ctx.organisation_id, TOKEN_LIMIT) or 0)
        return {
            "since": start.date().isoformat(),
            "this_month": {"tokens": self.tokens_this_month(), "limit": limit or None},
            "by_month": [{"month": r[0].date().isoformat()[:7], **shape(r, 1)} for r in rows(month)],
            "by_task": [{"agent": r[0], "task": r[1], **shape(r, 2)}
                        for r in rows(AIAnalysis.agent_code, AIAnalysis.task_code)],
            "by_user": [{"user": users.get(r[0], "Former user") if r[0] else "Unknown", **shape(r, 1)}
                        for r in by_user],
        }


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
