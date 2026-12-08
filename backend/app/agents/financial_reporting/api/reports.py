"""Financial reports: generate (Excel or PDF), list, download. Nothing is ever posted."""

import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel

from app.agents.financial_reporting.ingestion import AGENT
from app.agents.financial_reporting.permissions import P
from app.agents.financial_reporting.services.reports import KINDS, FinancialReportService
from app.platform.api.deps import DB, require_agent
from app.platform.services.context import OrgContext

router = APIRouter(tags=["financial reporting: reports"])
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.REPORT_VIEW))]
Generate = Annotated[OrgContext, Depends(require_agent(AGENT, P.REPORT_GENERATE))]


class GenerateBody(BaseModel):
    kind: str


@router.get("/report-kinds")
def report_kinds(ctx: View):
    return [{"kind": k, "label": v} for k, v in KINDS.items()]


@router.post("/runs/{run_id}/reports", status_code=status.HTTP_201_CREATED)
def generate(run_id: uuid.UUID, body: GenerateBody, ctx: Generate, db: DB):
    svc = FinancialReportService(db, ctx)
    return svc.out(svc.generate(run_id, body.kind))


@router.get("/runs/{run_id}/reports")
def list_for_run(run_id: uuid.UUID, ctx: View, db: DB):
    return FinancialReportService(db, ctx).history(run_id)


@router.get("/reports")
def list_all(ctx: View, db: DB, limit: Annotated[int, Query(ge=1, le=500)] = 100):
    return FinancialReportService(db, ctx).history(limit=limit)


@router.get("/reports/{report_id}/download")
def download(report_id: uuid.UUID, ctx: View, db: DB):
    r, data = FinancialReportService(db, ctx).download(report_id)
    return Response(content=data, media_type=r.content_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(r.file_name)}",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", "X-Content-SHA256": r.sha256})
