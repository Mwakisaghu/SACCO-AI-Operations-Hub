"""Bank Reconciliation imports: bank statements and cashbook extracts."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.agents.bank_reconciliation.ingestion import AGENT, BANK_STATEMENT, CASHBOOK
from app.agents.bank_reconciliation.models import BankStatement, BankTransaction, CashbookExtract, CashbookTransaction
from app.agents.bank_reconciliation.permissions import P
from app.agents.bank_reconciliation.templates import csv_template, xlsx_template
from app.core.errors import Gone
from app.core.permissions import Perm
from app.platform.api.deps import DB, require_agent
from app.platform.api.upload import read_limited
from app.platform.ingestion.mapping import MappingConfig
from app.platform.ingestion.service import IngestionService
from app.platform.models import ImportBatch, UploadedFile, User
from app.platform.services.context import OrgContext
from app.platform.storage import get_storage

router = APIRouter(tags=["bank reconciliation: imports"])
Import = Annotated[OrgContext, Depends(require_agent(AGENT, P.IMPORT))]
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.VIEW))]

Kind = Literal["bank_statement", "cashbook"]
SCHEMA = {"bank_statement": BANK_STATEMENT, "cashbook": CASHBOOK}
KIND = {v: k for k, v in SCHEMA.items()}


def batch_out(db, b: ImportBatch, *, detail: bool = False, svc: IngestionService | None = None) -> dict:
    f = db.get(UploadedFile, b.uploaded_file_id)
    names = dict(db.execute(select(User.id, User.full_name).where(
        User.id.in_([u for u in (b.created_by, b.accepted_by, b.discarded_by) if u]))).all())
    out = {
        "id": str(b.id), "kind": KIND[b.target_schema], "target_schema": b.target_schema, "status": b.status,
        "context": {k: v for k, v in b.context.items() if not k.startswith("_")},
        "file": {"id": str(f.id), "name": f.original_filename, "format": f.detected_format, "size": f.size_bytes,
                 "sha256": f.sha256, "purged_at": f.purged_at.isoformat() if f.purged_at else None},
        "summary": b.summary, "blocking": (b.report or {}).get("blocking"),
        "error_count": (b.report or {}).get("error_count"), "warning_count": (b.report or {}).get("warning_count"),
        "profile_id": str(b.profile_id) if b.profile_id else None,
        "bank_profile": b.context.get("bank_profile"),
        "statement": (b.table_meta or {}).get("statement"),
        "created_at": b.created_at.isoformat(), "created_by": names.get(b.created_by),
        "accepted_at": b.accepted_at.isoformat() if b.accepted_at else None, "accepted_by": names.get(b.accepted_by),
        "discarded_at": b.discarded_at.isoformat() if b.discarded_at else None,
        "discarded_by": names.get(b.discarded_by), "discard_reason": b.discard_reason,
    }
    if detail:
        v = svc.view(b)
        out.update({"report": b.report, "mapping": b.mapping, "table": {k: v2 for k, v2 in b.table_meta.items()
                                                                        if k != "suggested_mapping"},
                    "suggested_mapping": v.suggested_mapping, "preview": v.preview,
                    "profile": {"id": str(v.profile.id), "profile_key": str(v.profile.profile_key),
                                "name": v.profile.name, "version": v.profile.version} if v.profile else None})
    return out


@router.post("/imports", status_code=201)
async def upload(ctx: Import, db: DB, kind: Annotated[Kind, Form()], bank_account_id: Annotated[str, Form()],
                 period_start: Annotated[str, Form()], period_end: Annotated[str, Form()],
                 file: Annotated[UploadFile, File()],
                 opening_balance: Annotated[str | None, Form()] = None,
                 closing_balance: Annotated[str | None, Form()] = None,
                 profile_id: Annotated[uuid.UUID | None, Form()] = None,
                 bank_profile: Annotated[str | None, Form(max_length=50)] = None):
    data = await read_limited(file)
    svc = IngestionService(db, ctx)
    b = svc.upload(agent_code=AGENT, target_schema=SCHEMA[kind], filename=file.filename or "upload",
                   content_type=file.content_type, data=data, profile_id=profile_id,
                   context_input={"bank_account_id": bank_account_id, "period_start": period_start,
                                  "period_end": period_end, "opening_balance": opening_balance,
                                  "closing_balance": closing_balance, "bank_profile": bank_profile})
    return batch_out(db, b, detail=True, svc=svc)


@router.get("/imports")
def list_imports(ctx: View, db: DB, kind: Kind | None = None, status: str | None = None,
                 bank_account_id: str | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 50,
                 offset: Annotated[int, Query(ge=0)] = 0):
    rows, total = IngestionService(db, ctx).list_batches(
        AGENT, target_schema=SCHEMA[kind] if kind else None, status=status,
        context_filters={"bank_account_id": bank_account_id} if bank_account_id else None, limit=limit, offset=offset)
    return {"items": [batch_out(db, b) for b in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/imports/{batch_id}")
def get_import(batch_id: uuid.UUID, ctx: View, db: DB):
    svc = IngestionService(db, ctx)
    return batch_out(db, svc.get_batch(batch_id, AGENT), detail=True, svc=svc)


@router.get("/imports/{batch_id}/rows")
def import_rows(batch_id: uuid.UUID, ctx: View, db: DB, status: str | None = None,
                limit: Annotated[int, Query(ge=1, le=500)] = 100, offset: Annotated[int, Query(ge=0)] = 0):
    svc = IngestionService(db, ctx)
    rows, total = svc.list_rows(svc.get_batch(batch_id, AGENT), status=status, limit=limit, offset=offset)
    return {"items": [{"id": str(r.id), "row_number": r.row_number, "status": r.status, "raw": r.raw,
                       "normalised": r.normalised, "issues": r.issues} for r in rows],
            "total": total, "limit": limit, "offset": offset}


class MappingRequest(BaseModel):
    config: MappingConfig
    save_as: str | None = Field(default=None, min_length=2, max_length=150)
    update_profile_key: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)


@router.post("/imports/{batch_id}/mapping")
def apply_mapping(batch_id: uuid.UUID, body: MappingRequest, ctx: Import, db: DB):
    svc = IngestionService(db, ctx)
    b = svc.apply_mapping(batch_id, AGENT, body.config, save_as=body.save_as,
                          update_profile_key=body.update_profile_key, note=body.note,
                          can_manage_profiles=ctx.has(Perm.MAPPING_MANAGE))
    return batch_out(db, b, detail=True, svc=svc)


@router.post("/imports/{batch_id}/accept")
def accept(batch_id: uuid.UUID, ctx: Import, db: DB):
    svc = IngestionService(db, ctx)
    result = svc.accept(batch_id, AGENT)
    return {**batch_out(db, svc.get_batch(batch_id, AGENT)), "result": result}


class DiscardRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/imports/{batch_id}/discard")
def discard(batch_id: uuid.UUID, body: DiscardRequest, ctx: Import, db: DB):
    return batch_out(db, IngestionService(db, ctx).discard(batch_id, AGENT, body.reason))


@router.get("/imports/{batch_id}/file")
def download_original(batch_id: uuid.UUID, ctx: View, db: DB):
    svc = IngestionService(db, ctx)
    f = svc.file_for(svc.get_batch(batch_id, AGENT))
    if f.purged_at:
        raise Gone(f"The original file was deleted on {f.purged_at:%d %b %Y} after the retention period. "
                   "Its rows and transactions are kept.")
    return Response(get_storage().read(f.storage_key), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{_safe(f.original_filename)}"'})


@router.get("/templates/{kind}.{fmt}")
def template(kind: Kind, fmt: Literal["xlsx", "csv"], ctx: View):
    name = f"{'Bank_Statement' if kind == 'bank_statement' else 'Cashbook'}_Import_Template.{fmt}"
    if fmt == "xlsx":
        body, mt = xlsx_template(SCHEMA[kind]), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        body, mt = csv_template(SCHEMA[kind]), "text/csv"
    return Response(body, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# --- accepted data ---------------------------------------------------------------------------------
@router.get("/statements")
def list_statements(ctx: View, db: DB, bank_account_id: uuid.UUID | None = None):
    out = []
    for model, kind in ((BankStatement, "bank_statement"), (CashbookExtract, "cashbook")):
        q = select(model).where(model.organisation_id == ctx.organisation_id)
        if bank_account_id:
            q = q.where(model.bank_account_id == bank_account_id)
        for s in db.scalars(q.order_by(model.period_end.desc())):
            out.append({"id": str(s.id), "kind": kind, "bank_account_id": str(s.bank_account_id),
                        "import_batch_id": str(s.import_batch_id), "period_start": s.period_start.isoformat(),
                        "period_end": s.period_end.isoformat(), "currency": s.currency,
                        "opening_balance": _m(s.opening_balance), "closing_balance": _m(s.closing_balance),
                        "total_debits": _m(s.total_debits), "total_credits": _m(s.total_credits),
                        "transaction_count": s.transaction_count})
    return sorted(out, key=lambda s: s["period_end"], reverse=True)


@router.get("/transactions")
def list_transactions(ctx: View, db: DB, kind: Kind, bank_account_id: uuid.UUID | None = None,
                      import_batch_id: uuid.UUID | None = None, search: str | None = None,
                      limit: Annotated[int, Query(ge=1, le=500)] = 100, offset: Annotated[int, Query(ge=0)] = 0):
    model = BankTransaction if kind == "bank_statement" else CashbookTransaction
    date_col = model.transaction_date if kind == "bank_statement" else model.posting_date
    q = select(model).where(model.organisation_id == ctx.organisation_id)
    if bank_account_id:
        q = q.where(model.bank_account_id == bank_account_id)
    if import_batch_id:
        q = q.where(model.import_batch_id == import_batch_id)
    if search:
        like = f"%{search.strip()}%"
        ref = model.reference if kind == "bank_statement" else model.document_no
        q = q.where(model.description.ilike(like) | ref.ilike(like))
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    items = []
    for t in db.scalars(q.order_by(date_col, model.source_row_number).limit(limit).offset(offset)):
        items.append({"id": str(t.id), "date": (t.transaction_date if kind == "bank_statement" else t.posting_date)
                      .isoformat(), "reference": t.reference if kind == "bank_statement" else
                      (t.document_no or t.external_document_no), "description": t.description,
                      "debit": _m(t.debit), "credit": _m(t.credit), "signed_amount": _m(t.signed_amount),
                      "currency": t.currency, "source_row_number": t.source_row_number,
                      "validation_status": t.validation_status, "match_status": t.match_status,
                      "running_balance": _m(t.running_balance) if kind == "bank_statement" else None})
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def _m(d):
    return None if d is None else f"{d:.2f}"


def _safe(name: str) -> str:
    return "".join(c for c in name if c.isalnum() or c in " ._-")[:150] or "file"

