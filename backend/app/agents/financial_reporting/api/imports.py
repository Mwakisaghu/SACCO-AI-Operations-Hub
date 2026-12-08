"""Financial Reporting imports: chart of accounts, trial balances and budgets, G/L entries, fixed asset
registers, loan portfolios and account mappings. Built on the platform import pipeline."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agents.financial_reporting.ingestion import (
    ACCOUNT_MAPPING,
    AGENT,
    CHART,
    FIXED_ASSETS,
    GL_ENTRIES,
    LOAN_PORTFOLIO,
    TRIAL_BALANCE,
)
from app.agents.financial_reporting.models import FrDataset
from app.agents.financial_reporting.permissions import P
from app.core.errors import Gone
from app.core.permissions import Perm
from app.platform.api.deps import DB, require_agent
from app.platform.api.upload import read_limited
from app.platform.ingestion.mapping import MappingConfig
from app.platform.ingestion.schemas import get_schema
from app.platform.ingestion.service import IngestionService
from app.platform.ingestion.templates import csv_template, xlsx_template
from app.platform.models import ImportBatch, UploadedFile, User
from app.platform.services.context import OrgContext
from app.platform.storage import get_storage

router = APIRouter(tags=["financial reporting: imports"])
Import = Annotated[OrgContext, Depends(require_agent(AGENT, P.IMPORT))]
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.VIEW))]

Kind = Literal["chart_of_accounts", "trial_balance", "gl_entries", "fixed_assets", "loan_portfolio",
               "account_mapping"]
SCHEMA = {"chart_of_accounts": CHART, "trial_balance": TRIAL_BALANCE, "gl_entries": GL_ENTRIES,
          "fixed_assets": FIXED_ASSETS, "loan_portfolio": LOAN_PORTFOLIO, "account_mapping": ACCOUNT_MAPPING}
KIND = {v: k for k, v in SCHEMA.items()}
TEMPLATE_NAMES = {"chart_of_accounts": "Chart_of_Accounts", "trial_balance": "Trial_Balance",
                  "gl_entries": "GL_Entries", "fixed_assets": "Fixed_Asset_Register",
                  "loan_portfolio": "Loan_Portfolio", "account_mapping": "Account_Mappings"}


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
        "created_at": b.created_at.isoformat(), "created_by": names.get(b.created_by),
        "accepted_at": b.accepted_at.isoformat() if b.accepted_at else None, "accepted_by": names.get(b.accepted_by),
        "discarded_at": b.discarded_at.isoformat() if b.discarded_at else None,
        "discarded_by": names.get(b.discarded_by), "discard_reason": b.discard_reason,
    }
    if detail:
        v = svc.view(b) if not f.purged_at else None
        out.update({"report": b.report, "mapping": b.mapping,
                    "table": {k: v2 for k, v2 in b.table_meta.items() if k != "suggested_mapping"},
                    "suggested_mapping": v.suggested_mapping if v else None, "preview": v.preview if v else [],
                    "schema": get_schema(b.target_schema).describe(),
                    "profile": {"id": str(v.profile.id), "profile_key": str(v.profile.profile_key),
                                "name": v.profile.name, "version": v.profile.version} if v and v.profile else None})
    return out


@router.post("/imports", status_code=201)
async def upload(ctx: Import, db: DB, kind: Annotated[Kind, Form()], file: Annotated[UploadFile, File()],
                 period_start: Annotated[str | None, Form()] = None, period_end: Annotated[str | None, Form()] = None,
                 dataset_kind: Annotated[str | None, Form(max_length=10)] = None,
                 label: Annotated[str | None, Form(max_length=150)] = None,
                 includes_history: Annotated[str | None, Form(max_length=5)] = None,
                 opening_dataset_id: Annotated[str | None, Form(max_length=40)] = None,
                 as_at: Annotated[str | None, Form()] = None,
                 profile_id: Annotated[uuid.UUID | None, Form()] = None):
    data = await read_limited(file)
    svc = IngestionService(db, ctx)
    b = svc.upload(agent_code=AGENT, target_schema=SCHEMA[kind], filename=file.filename or "upload",
                   content_type=file.content_type, data=data, profile_id=profile_id,
                   context_input={"period_start": period_start, "period_end": period_end, "dataset_kind": dataset_kind,
                                  "label": label, "includes_history": includes_history,
                                  "opening_dataset_id": opening_dataset_id, "as_at": as_at})
    return batch_out(db, b, detail=True, svc=svc)


@router.get("/imports")
def list_imports(ctx: View, db: DB, kind: Kind | None = None, status: str | None = None,
                 limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0):
    rows, total = IngestionService(db, ctx).list_batches(AGENT, target_schema=SCHEMA[kind] if kind else None,
                                                         status=status, limit=limit, offset=offset)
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
def accept(batch_id: uuid.UUID, ctx: Import, db: DB, background_tasks: BackgroundTasks):
    svc = IngestionService(db, ctx)
    result = svc.accept(batch_id, AGENT)
    out = {**batch_out(db, svc.get_batch(batch_id, AGENT)), "result": result}
    # New accounting data: the financial analyst analyses it when automatic analysis is switched on (D-117).
    ds_id = (result or {}).get("dataset_id")
    new_actuals = ds_id and db.scalar(select(FrDataset.kind).where(FrDataset.id == uuid.UUID(ds_id))) == "actual"
    if new_actuals or out["target_schema"] in (FIXED_ASSETS, LOAN_PORTFOLIO):
        from app.agents.financial_reporting.analyst.services.monitoring import queue_after_import

        out["analysis_queued"] = bool(queue_after_import(db, ctx, background_tasks))
    return out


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
                   "Its rows and the data created from it are kept.")
    return Response(get_storage().read(f.storage_key), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{_safe(f.original_filename)}"'})


@router.get("/import-types")
def import_types(ctx: View):
    return [{"kind": k, **get_schema(v).describe(), "template_columns": list(get_schema(v).template_columns),
             "template_notes": list(get_schema(v).template_notes)} for k, v in SCHEMA.items()]


@router.get("/templates/{kind}.{fmt}")
def template(kind: Kind, fmt: Literal["xlsx", "csv"], ctx: View):
    name = f"{TEMPLATE_NAMES[kind]}_Import_Template.{fmt}"
    if fmt == "xlsx":
        body, mt = xlsx_template(SCHEMA[kind]), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        body, mt = csv_template(SCHEMA[kind]), "text/csv"
    return Response(body, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _safe(name: str) -> str:
    return "".join(c for c in name if c.isalnum() or c in " ._-")[:150] or "file"
