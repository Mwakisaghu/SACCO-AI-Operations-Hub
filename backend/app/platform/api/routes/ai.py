"""AI assistance: availability, running an agent's AI task, answer history, conversations and usage."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.core.permissions import Perm
from app.platform.ai.service import MAX_QUESTION, AIService, labels_for
from app.platform.api.deps import DB, require
from app.platform.models import AIAnalysis
from app.platform.services.context import OrgContext

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])
Use = Annotated[OrgContext, Depends(require(Perm.AI_USE))]
Manage = Annotated[OrgContext, Depends(require(Perm.SETTINGS_MANAGE))]

DISCLAIMER = ("AI assistance: it explains the data shown, it does not change it. Figures come from the "
              "reconciliation, not from the AI.")


class RunTask(BaseModel):
    subject_id: uuid.UUID
    question: str | None = Field(default=None, max_length=MAX_QUESTION + 200)  # trimmed, then checked exactly
    thread_id: uuid.UUID | None = None


def out(a: AIAnalysis, stale: bool | None = None, with_context: bool = False) -> dict:
    return {"id": str(a.id), "agent": a.agent_code, "task": a.task_code, "subject_type": a.subject_type,
            "subject_id": str(a.subject_id), "status": a.status, "provider": a.provider, "model": a.model,
            "output": a.output, "warnings": a.warnings, "error": a.error, "labels": labels_for(a),
            "question": a.question, "thread_id": str(a.thread_id) if a.thread_id else None,
            "input_tokens": a.input_tokens, "output_tokens": a.output_tokens, "duration_ms": a.duration_ms,
            "created_at": a.created_at.isoformat() if a.created_at else None, "stale": stale,
            "context": a.context if with_context else None, "disclaimer": DISCLAIMER}


@router.get("/status")
def status(ctx: Use, db: DB):
    return AIService(db, ctx).status()


@router.post("/tasks/{agent_code}/{task_code}")
def run_task(agent_code: str, task_code: str, body: RunTask, ctx: Use, db: DB):
    return out(AIService(db, ctx).run(agent_code, task_code, body.subject_id, body.question, body.thread_id),
               stale=False, with_context=True)


@router.get("/analyses")
def history(subject_type: str, subject_id: uuid.UUID, ctx: Use, db: DB, task: str | None = None,
            thread_id: uuid.UUID | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    svc = AIService(db, ctx)
    rows = svc.history(subject_type, subject_id, task, thread_id, limit)
    # Staleness only for the newest answer of each task: that is the one people act on.
    newest: dict[str, AIAnalysis] = {}
    for r in rows:
        newest.setdefault(r.task_code, r)
    stale = svc.stale_map(list(newest.values()))
    shown = {r.id for r in newest.values()}
    return [out(r, stale.get(r.id), with_context=r.id in shown) for r in rows]


@router.get("/threads")
def threads(subject_type: str, subject_id: uuid.UUID, ctx: Use, db: DB):
    return AIService(db, ctx).threads(subject_type, subject_id)


@router.get("/usage")
def usage(ctx: Manage, db: DB, months: Annotated[int, Query(ge=1, le=24)] = 6):
    return AIService(db, ctx).usage(months)
