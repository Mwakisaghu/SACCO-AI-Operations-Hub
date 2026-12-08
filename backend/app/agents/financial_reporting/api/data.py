"""Accepted data, account mappings, the reporting template, the overview and period presets."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field

from app.agents.financial_reporting.ingestion import AGENT
from app.agents.financial_reporting.permissions import P
from app.agents.financial_reporting.services.datasets import DataService
from app.agents.financial_reporting.services.mappings import MappingService
from app.agents.financial_reporting.services.templates import TemplateService
from app.platform.api.deps import DB, require_agent
from app.platform.services.context import OrgContext

router = APIRouter(tags=["financial reporting: data"])
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.VIEW))]
MapManage = Annotated[OrgContext, Depends(require_agent(AGENT, P.MAPPING_MANAGE))]
TemplateManage = Annotated[OrgContext, Depends(require_agent(AGENT, P.TEMPLATE_MANAGE))]


@router.get("/overview")
def overview(ctx: View, db: DB):
    return DataService(db, ctx).overview()


@router.get("/periods/presets")
def presets(ctx: View, db: DB, as_of: date | None = None):
    return DataService(db, ctx).period_presets(as_of)


@router.get("/datasets")
def datasets(ctx: View, db: DB, kind: str | None = Query(default=None, pattern="^(actual|budget)$")):
    return DataService(db, ctx).datasets(kind)


@router.get("/datasets/{dataset_id}")
def dataset(dataset_id: uuid.UUID, ctx: View, db: DB):
    return DataService(db, ctx).dataset_detail(dataset_id)


@router.get("/datasets/{dataset_id}/accounts/{account_no}")
def drilldown(dataset_id: uuid.UUID, account_no: str, ctx: View, db: DB,
              limit: Annotated[int, Query(ge=1, le=1000)] = 200, offset: Annotated[int, Query(ge=0)] = 0):
    return DataService(db, ctx).account_drilldown(dataset_id, account_no, limit, offset)


@router.get("/asset-registers")
def registers(ctx: View, db: DB):
    return DataService(db, ctx).registers()


@router.get("/loan-portfolios")
def portfolios(ctx: View, db: DB):
    return DataService(db, ctx).portfolios()


# --- account mappings -------------------------------------------------------------------------------------
@router.get("/mappings")
def mappings(ctx: View, db: DB, as_at: date | None = None):
    return MappingService(db, ctx).accounts(as_at)


class MappingBody(BaseModel):
    account_no: str = Field(min_length=1, max_length=40)
    line_code: str = Field(min_length=1, max_length=50)
    effective_from: date | None = None
    effective_to: date | None = None
    mapping_id: uuid.UUID | None = None


@router.post("/mappings")
def save_mapping(body: MappingBody, ctx: MapManage, db: DB):
    return MappingService(db, ctx).save(body.account_no, body.line_code, body.effective_from, body.effective_to,
                                        body.mapping_id)


@router.post("/mappings/suggest")
def suggest(ctx: MapManage, db: DB):
    return MappingService(db, ctx).suggest_unmapped()


class ConfirmBody(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=2000)


@router.post("/mappings/confirm")
def confirm(body: ConfirmBody, ctx: MapManage, db: DB):
    return MappingService(db, ctx).confirm(body.ids)


@router.delete("/mappings/{mapping_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mapping(mapping_id: uuid.UUID, ctx: MapManage, db: DB):
    MappingService(db, ctx).delete(mapping_id)


@router.get("/mappings/export.csv")
def export_mappings(ctx: View, db: DB):
    return Response(MappingService(db, ctx).export_csv(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="Account_Mappings.csv"'})


# --- template --------------------------------------------------------------------------------------------
@router.get("/template")
def get_template(ctx: View, db: DB):
    return TemplateService(db, ctx).current()


@router.get("/template/versions")
def template_versions(ctx: View, db: DB):
    return TemplateService(db, ctx).versions()


class TemplateBody(BaseModel):
    config: dict
    note: str | None = Field(default=None, max_length=500)


@router.put("/template")
def save_template(body: TemplateBody, ctx: TemplateManage, db: DB):
    return TemplateService(db, ctx).save(body.config, body.note)


@router.post("/template/reset")
def reset_template(ctx: TemplateManage, db: DB):
    return TemplateService(db, ctx).save({}, None, reset=True)
