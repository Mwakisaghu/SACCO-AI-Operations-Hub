"""AI assistance: availability, running an agent's AI task, and the history of answers."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.permissions import Perm
from app.platform.ai.service import AIService, labels_for
from app.platform.api.deps import DB, require
from app.platform.models import AIAnalysis
from app.platform.services.context import OrgContext

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])
Use = Annotated[OrgContext, Depends(require(Perm.AI_USE))]


class RunTask(BaseModel):
    subject_id: uuid.UUID


def out(a: AIAnalysis) -> dict:
    return {"id": str(a.id), "agent": a.agent_code, "task": a.task_code, "subject_type": a.subject_type,
            "subject_id": str(a.subject_id), "status": a.status, "provider": a.provider, "model": a.model,
            "output": a.output, "warnings": a.warnings, "error": a.error, "labels": labels_for(a),
            "input_tokens": a.input_tokens, "output_tokens": a.output_tokens, "duration_ms": a.duration_ms,
            "created_at": a.created_at.isoformat() if a.created_at else None,
            "disclaimer": "AI assistance: it explains the data shown, it does not change it. Figures come from "
                          "the reconciliation, not from the AI."}


@router.get("/status")
def status(ctx: Use, db: DB):
    return AIService(db, ctx).status()


@router.post("/tasks/{agent_code}/{task_code}")
def run_task(agent_code: str, task_code: str, body: RunTask, ctx: Use, db: DB):
    return out(AIService(db, ctx).run(agent_code, task_code, body.subject_id))


@router.get("/analyses")
def history(subject_type: str, subject_id: uuid.UUID, ctx: Use, db: DB):
    return [out(a) for a in AIService(db, ctx).history(subject_type, subject_id)]
