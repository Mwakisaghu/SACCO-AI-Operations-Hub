"""Reconciliations, matching runs, match review and the Exception Centre."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from pydantic import BaseModel, Field

from app.agents.bank_reconciliation.domain.classification import (
    CLASSIFICATIONS,
    MANUAL_ONLY,
)
from app.agents.bank_reconciliation.domain.matching import RULE_LABELS
from app.agents.bank_reconciliation.ingestion import AGENT
from app.agents.bank_reconciliation.models import BankAccount, ReconciliationRun
from app.agents.bank_reconciliation.permissions import P
from app.agents.bank_reconciliation.services.exceptions import ExceptionService
from app.agents.bank_reconciliation.services.reconciliation import ReconciliationService
from app.platform.api.deps import DB, require_agent
from app.platform.models import OperationRun
from app.platform.services.context import OrgContext

router = APIRouter(tags=["bank reconciliation: reconciliations"])
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.VIEW))]
Run = Annotated[OrgContext, Depends(require_agent(AGENT, P.RUN))]
Review = Annotated[OrgContext, Depends(require_agent(AGENT, P.MATCH_REVIEW))]
Reverse = Annotated[OrgContext, Depends(require_agent(AGENT, P.MATCH_REVERSE))]
Manage = Annotated[OrgContext, Depends(require_agent(AGENT, P.EXCEPTION_MANAGE))]
RunRef = uuid.UUID | Literal["current"]


def j(v):
    """JSON-safe output: Decimal as a fixed 2-dp string (never float)."""
    if isinstance(v, dict):
        return {k: j(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [j(x) for x in v]
    if isinstance(v, Decimal):
        return f"{v:.2f}"
    if isinstance(v, uuid.UUID):
        return str(v)
    return v


class ReconciliationCreate(BaseModel):
    bank_account_id: uuid.UUID
    period_start: date
    period_end: date
    notes: str | None = Field(default=None, max_length=2000)


class Reason(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class OptionalReason(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class ManualMatch(BaseModel):
    bank_transaction_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    cashbook_transaction_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    reason: str = Field(min_length=3, max_length=2000)


class Reclassify(BaseModel):
    classification: str
    reason: str = Field(min_length=3, max_length=2000)


class Note(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


def rec_out(svc: ReconciliationService, rec, *, detail=False) -> dict:
    acct = svc.db.get(BankAccount, rec.bank_account_id)
    out = {"id": rec.id, "bank_account_id": rec.bank_account_id, "period_start": rec.period_start,
           "period_end": rec.period_end, "status": rec.status, "current_run_id": rec.current_run_id,
           "previous_reconciliation_id": rec.previous_reconciliation_id, "notes": rec.notes,
           "created_at": rec.created_at, "updated_at": rec.updated_at, "completed_at": rec.completed_at,
           "bank_account": {"id": acct.id, "bank_name": acct.bank_name, "account_name": acct.account_name,
                            "account_number": acct.account_number, "currency": acct.currency}}
    current = svc.db.get(ReconciliationRun, rec.current_run_id) if rec.current_run_id else None
    out["current_run"] = run_out(svc, current) if current else None
    if detail:
        out["inputs"] = svc.inputs(rec)
    return out


def run_out(svc: ReconciliationService, rr, op: OperationRun | None = None) -> dict:
    op = op or svc.db.get(OperationRun, rr.operation_run_id)
    out = {"id": rr.id, "run_number": rr.run_number, "is_current": rr.is_current, "status": op.status,
           "progress": op.progress, "progress_message": op.progress_message, "error": op.error,
           "config": rr.config, "stats": rr.stats, "created_at": rr.created_at, "started_at": op.started_at,
           "finished_at": op.finished_at, "operation_run_id": op.id}
    if op.status == "completed":
        out["summary"] = svc.run_summary(rr)
    return out


@router.get("/reconciliation-meta")
def meta(ctx: View):
    return {"classifications": [{"code": k, "label": v, "manual_only": k in MANUAL_ONLY}
                                for k, v in CLASSIFICATIONS.items()],
            "rules": [{"code": k, "label": v} for k, v in RULE_LABELS.items()]}


@router.get("/reconciliations")
def list_reconciliations(ctx: View, db: DB, bank_account_id: uuid.UUID | None = None,
                         status_filter: Annotated[str | None, Query(alias="status")] = None):
    svc = ReconciliationService(db, ctx)
    return j([rec_out(svc, r) for r in svc.list_all(bank_account_id, status_filter)])


@router.post("/reconciliations", status_code=status.HTTP_201_CREATED)
def create_reconciliation(body: ReconciliationCreate, ctx: Run, db: DB):
    svc = ReconciliationService(db, ctx)
    return j(rec_out(svc, svc.create(body.bank_account_id, body.period_start, body.period_end, body.notes),
                     detail=True))


@router.get("/reconciliations/{rec_id}")
def get_reconciliation(rec_id: uuid.UUID, ctx: View, db: DB):
    svc = ReconciliationService(db, ctx)
    return j(rec_out(svc, svc.get(rec_id), detail=True))


@router.post("/reconciliations/{rec_id}/runs", status_code=status.HTTP_202_ACCEPTED)
def start_run(rec_id: uuid.UUID, ctx: Run, db: DB, background_tasks: BackgroundTasks):
    svc = ReconciliationService(db, ctx)
    return j(run_out(svc, svc.start_run(rec_id, background_tasks)))


@router.get("/reconciliations/{rec_id}/runs")
def list_runs(rec_id: uuid.UUID, ctx: View, db: DB):
    svc = ReconciliationService(db, ctx)
    return j([run_out(svc, rr, op) for rr, op in svc.runs(rec_id)])


@router.get("/reconciliations/{rec_id}/runs/{run_id}")
def get_run(rec_id: uuid.UUID, run_id: RunRef, ctx: View, db: DB):
    svc = ReconciliationService(db, ctx)
    return j(run_out(svc, svc.run(rec_id, run_id)))


@router.get("/reconciliations/{rec_id}/runs/{run_id}/matches")
def list_matches(rec_id: uuid.UUID, run_id: RunRef, ctx: View, db: DB, match_type: str | None = None,
                 review_status: str | None = None, search: str | None = None):
    return j(ReconciliationService(db, ctx).matches(rec_id, run_id, match_type=match_type,
                                                    review_status=review_status, search=search))


@router.get("/reconciliations/{rec_id}/runs/{run_id}/unmatched")
def list_unmatched(rec_id: uuid.UUID, run_id: RunRef, ctx: View, db: DB):
    return j(ReconciliationService(db, ctx).unmatched(rec_id, run_id))


@router.get("/reconciliations/{rec_id}/matches/{match_id}")
def get_match(rec_id: uuid.UUID, match_id: uuid.UUID, ctx: View, db: DB):
    return j(ReconciliationService(db, ctx).match_detail(rec_id, match_id))


@router.post("/reconciliations/{rec_id}/matches/{match_id}/confirm")
def confirm_match(rec_id: uuid.UUID, match_id: uuid.UUID, body: OptionalReason, ctx: Review, db: DB):
    svc = ReconciliationService(db, ctx)
    svc.confirm(rec_id, match_id, body.reason)
    return j(svc.match_detail(rec_id, match_id))


@router.post("/reconciliations/{rec_id}/matches/{match_id}/reject")
def reject_match(rec_id: uuid.UUID, match_id: uuid.UUID, body: Reason, ctx: Review, db: DB):
    svc = ReconciliationService(db, ctx)
    svc.reject(rec_id, match_id, body.reason)
    return j(svc.match_detail(rec_id, match_id))


@router.post("/reconciliations/{rec_id}/matches/{match_id}/reverse")
def reverse_match(rec_id: uuid.UUID, match_id: uuid.UUID, body: Reason, ctx: Reverse, db: DB):
    svc = ReconciliationService(db, ctx)
    svc.reverse(rec_id, match_id, body.reason)
    return j(svc.match_detail(rec_id, match_id))


@router.post("/reconciliations/{rec_id}/matches", status_code=status.HTTP_201_CREATED)
def manual_match(rec_id: uuid.UUID, body: ManualMatch, ctx: Review, db: DB):
    svc = ReconciliationService(db, ctx)
    m = svc.manual_match(rec_id, body.bank_transaction_ids, body.cashbook_transaction_ids, body.reason)
    return j(svc.match_detail(rec_id, m.id))


# --- Exception Centre ------------------------------------------------------------------------------------
@router.get("/exceptions")
def list_exceptions(ctx: View, db: DB, reconciliation_id: uuid.UUID | None = None,
                    bank_account_id: uuid.UUID | None = None, classification: str | None = None,
                    status_filter: Annotated[str | None, Query(alias="status")] = None,
                    side: Literal["bank", "book"] | None = None, search: str | None = None,
                    long_outstanding: bool | None = None, prior_period: bool | None = None,
                    include_history: bool = False, limit: Annotated[int, Query(ge=1, le=1000)] = 500,
                    offset: Annotated[int, Query(ge=0)] = 0):
    return j(ExceptionService(db, ctx).search(
        reconciliation_id=reconciliation_id, bank_account_id=bank_account_id, classification=classification,
        status=status_filter, side=side, search=search, long_outstanding=long_outstanding,
        prior_period=prior_period, include_history=include_history, limit=limit, offset=offset))


@router.get("/exceptions/{exception_id}")
def get_exception(exception_id: uuid.UUID, ctx: View, db: DB):
    svc = ExceptionService(db, ctx)
    return j(svc.out(svc.get(exception_id), notes=True))


@router.post("/exceptions/{exception_id}/reclassify")
def reclassify(exception_id: uuid.UUID, body: Reclassify, ctx: Manage, db: DB):
    svc = ExceptionService(db, ctx)
    return j(svc.out(svc.reclassify(exception_id, body.classification, body.reason), notes=True))


@router.post("/exceptions/{exception_id}/resolve")
def resolve(exception_id: uuid.UUID, body: Reason, ctx: Manage, db: DB):
    svc = ExceptionService(db, ctx)
    return j(svc.out(svc.resolve(exception_id, body.reason), notes=True))


@router.post("/exceptions/{exception_id}/reopen")
def reopen(exception_id: uuid.UUID, body: Reason, ctx: Manage, db: DB):
    svc = ExceptionService(db, ctx)
    return j(svc.out(svc.reopen(exception_id, body.reason), notes=True))


@router.post("/exceptions/{exception_id}/notes", status_code=status.HTTP_201_CREATED)
def add_note(exception_id: uuid.UUID, body: Note, ctx: Manage, db: DB):
    return j(ExceptionService(db, ctx).add_note(exception_id, body.body))
