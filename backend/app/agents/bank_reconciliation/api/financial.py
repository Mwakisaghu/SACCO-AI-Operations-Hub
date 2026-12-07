"""Reconciliation calculation, adjustments, supporting documents and completion (Phase 5)."""

import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from pydantic import BaseModel, Field

from app.agents.bank_reconciliation.api.reconciliations import j
from app.agents.bank_reconciliation.ingestion import AGENT
from app.agents.bank_reconciliation.permissions import P
from app.agents.bank_reconciliation.services.financial import FinancialService
from app.platform.api.deps import DB, require_agent
from app.platform.api.upload import read_limited
from app.platform.services.context import OrgContext

router = APIRouter(tags=["bank reconciliation: calculation and completion"])
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.VIEW))]
Adjust = Annotated[OrgContext, Depends(require_agent(AGENT, P.ADJUST))]
Evidence = Annotated[OrgContext, Depends(require_agent(AGENT, P.EXCEPTION_MANAGE))]
Complete = Annotated[OrgContext, Depends(require_agent(AGENT, P.COMPLETE))]
BASE = "/reconciliations/{rec_id}"


class Reason(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class Accept(BaseModel):
    ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    all_proposed: bool = False


class ManualAdjustment(BaseModel):
    component: Literal["deposits_in_transit", "unpresented_payments", "bank_errors", "unrecorded_bank_credits",
                       "unrecorded_bank_debits", "cashbook_corrections"]
    amount: str = Field(min_length=1, max_length=30)
    description: str = Field(min_length=3, max_length=2000)
    transaction_side: Literal["bank", "book"] | None = None
    transaction_id: uuid.UUID | None = None


class CompleteBody(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


@router.get(f"{BASE}/calculation")
def calculation(rec_id: uuid.UUID, ctx: View, db: DB):
    return j(FinancialService(db, ctx).calculation(rec_id))


@router.get(f"{BASE}/adjustments")
def adjustments(rec_id: uuid.UUID, ctx: View, db: DB, status: str | None = None):
    return j(FinancialService(db, ctx).list_adjustments(rec_id, status))


@router.post(f"{BASE}/adjustments", status_code=status.HTTP_201_CREATED)
def create_adjustment(rec_id: uuid.UUID, body: ManualAdjustment, ctx: Adjust, db: DB):
    svc = FinancialService(db, ctx)
    a = svc.create_manual(rec_id, component=body.component, amount=body.amount, description=body.description,
                          transaction_side=body.transaction_side, transaction_id=body.transaction_id)
    return j(svc.adjustment_out(a))


@router.post(f"{BASE}/adjustments/accept")
def accept(rec_id: uuid.UUID, body: Accept, ctx: Adjust, db: DB):
    return {"accepted": FinancialService(db, ctx).accept(rec_id, body.ids, body.all_proposed)}


@router.post(f"{BASE}/adjustments/{{adj_id}}/reject")
def reject(rec_id: uuid.UUID, adj_id: uuid.UUID, body: Reason, ctx: Adjust, db: DB):
    svc = FinancialService(db, ctx)
    return j(svc.adjustment_out(svc.reject(rec_id, adj_id, body.reason)))


@router.post(f"{BASE}/adjustments/{{adj_id}}/restore")
def restore(rec_id: uuid.UUID, adj_id: uuid.UUID, body: Reason, ctx: Adjust, db: DB):
    svc = FinancialService(db, ctx)
    return j(svc.adjustment_out(svc.restore(rec_id, adj_id, body.reason)))


@router.post(f"{BASE}/adjustments/{{adj_id}}/withdraw")
def withdraw(rec_id: uuid.UUID, adj_id: uuid.UUID, body: Reason, ctx: Adjust, db: DB):
    svc = FinancialService(db, ctx)
    return j(svc.adjustment_out(svc.withdraw(rec_id, adj_id, body.reason)))


@router.get(f"{BASE}/documents")
def documents(rec_id: uuid.UUID, ctx: View, db: DB, exception_id: uuid.UUID | None = None,
              adjustment_id: uuid.UUID | None = None, include_removed: bool = False):
    return FinancialService(db, ctx).documents(rec_id, exception_id=exception_id, adjustment_id=adjustment_id,
                                               include_removed=include_removed)


@router.post(f"{BASE}/documents", status_code=status.HTTP_201_CREATED)
async def upload_document(rec_id: uuid.UUID, ctx: Evidence, db: DB, file: Annotated[UploadFile, File()],
                          description: Annotated[str | None, Form()] = None,
                          exception_id: Annotated[uuid.UUID | None, Form()] = None,
                          adjustment_id: Annotated[uuid.UUID | None, Form()] = None):
    data = await read_limited(file)
    svc = FinancialService(db, ctx)
    doc = svc.upload(rec_id, file_name=file.filename or "document", data=data, description=description,
                     exception_id=exception_id, adjustment_id=adjustment_id)
    return svc.document_out(doc)


@router.get(f"{BASE}/documents/{{doc_id}}/download")
def download_document(rec_id: uuid.UUID, doc_id: uuid.UUID, ctx: View, db: DB):
    doc, data = FinancialService(db, ctx).download(rec_id, doc_id)
    return Response(content=data, media_type=doc.content_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc.file_name)}",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.post(f"{BASE}/documents/{{doc_id}}/remove")
def remove_document(rec_id: uuid.UUID, doc_id: uuid.UUID, body: Reason, ctx: Evidence, db: DB):
    svc = FinancialService(db, ctx)
    return svc.document_out(svc.remove_document(rec_id, doc_id, body.reason))


@router.post(f"{BASE}/complete")
def complete(rec_id: uuid.UUID, body: CompleteBody, ctx: Complete, db: DB):
    return j(FinancialService(db, ctx).complete(rec_id, body.note))


@router.post(f"{BASE}/reopen")
def reopen(rec_id: uuid.UUID, body: Reason, ctx: Complete, db: DB):
    return j(FinancialService(db, ctx).reopen(rec_id, body.reason))


@router.get(f"{BASE}/completions")
def completions(rec_id: uuid.UUID, ctx: View, db: DB):
    return j(FinancialService(db, ctx).history(rec_id))
