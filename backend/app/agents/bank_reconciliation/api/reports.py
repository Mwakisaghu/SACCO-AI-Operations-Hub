"""Reports and Business Central outputs (Phase 7): generate, list, download. Nothing is ever posted."""

import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field

from app.agents.bank_reconciliation.api.reconciliations import j
from app.agents.bank_reconciliation.ingestion import AGENT
from app.agents.bank_reconciliation.permissions import P
from app.agents.bank_reconciliation.reports.journal import (
    CATEGORIES,
    DEFAULT_COLUMNS,
    JournalOptions,
)
from app.agents.bank_reconciliation.services.reports import ReportService
from app.platform.api.deps import DB, require_agent
from app.platform.services.context import OrgContext

router = APIRouter(tags=["bank reconciliation: reports"])
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.REPORT_VIEW))]
Generate = Annotated[OrgContext, Depends(require_agent(AGENT, P.REPORT_GENERATE))]
Kind = Literal["reconciliation_workbook", "reconciliation_statement_pdf", "exception_report_pdf", "bc_general_journal"]


class JournalBody(BaseModel):
    bc_bank_account_no: str = Field(default="", max_length=20)
    offset_accounts: dict[str, str | None] = Field(default_factory=dict)
    document_no_prefix: str = Field(default="BREC", max_length=8)
    posting_date: Literal["transaction", "period_end"] = "transaction"
    columns: list[str] = Field(default_factory=lambda: list(DEFAULT_COLUMNS), max_length=20)
    template_name: str | None = Field(default=None, max_length=10)
    batch_name: str | None = Field(default=None, max_length=10)
    file_format: Literal["xlsx", "csv"] = "xlsx"


class GenerateBody(BaseModel):
    kind: Kind
    include_ai_commentary: bool = True
    journal: JournalBody | None = None


@router.post("/reconciliations/{rec_id}/reports", status_code=status.HTTP_201_CREATED)
def generate(rec_id: uuid.UUID, body: GenerateBody, ctx: Generate, db: DB):
    opts = None
    if body.journal is not None:
        jb = body.journal
        opts = JournalOptions(bc_bank_account_no=jb.bc_bank_account_no.strip(),
                              offset_accounts={k: ((jb.offset_accounts.get(k) or "").strip() or None)
                                               for k in {*CATEGORIES, *jb.offset_accounts}},
                              document_no_prefix=jb.document_no_prefix.strip(), posting_date=jb.posting_date,
                              columns=tuple(jb.columns), template_name=(jb.template_name or "").strip() or None,
                              batch_name=(jb.batch_name or "").strip() or None, file_format=jb.file_format)
    svc = ReportService(db, ctx)
    row = svc.generate(rec_id, body.kind, include_ai_commentary=body.include_ai_commentary, journal=opts)
    return j(svc.out(row, out_of_date=False))


@router.get("/reconciliations/{rec_id}/reports")
def list_for_reconciliation(rec_id: uuid.UUID, ctx: View, db: DB, kind: Kind | None = None):
    return j(ReportService(db, ctx).history(rec_id=rec_id, kind=kind))


@router.get("/reconciliations/{rec_id}/reports/journal-defaults")
def journal_defaults(rec_id: uuid.UUID, ctx: View, db: DB):
    return j(ReportService(db, ctx).journal_defaults(rec_id))


@router.get("/reports")
def list_all(ctx: View, db: DB, bank_account_id: uuid.UUID | None = None, kind: Kind | None = None,
             limit: Annotated[int, Query(ge=1, le=500)] = 100):
    return j(ReportService(db, ctx).history(bank_account_id=bank_account_id, kind=kind, limit=limit))


@router.get("/reports/{report_id}/download")
def download(report_id: uuid.UUID, ctx: View, db: DB):
    r, data = ReportService(db, ctx).download(report_id)
    return Response(content=data, media_type=r.content_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(r.file_name)}",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", "X-Content-SHA256": r.sha256})
