"""Reporting runs: create, list, view results, exceptions with review notes, and commentary."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from app.agents.financial_reporting.ingestion import AGENT
from app.agents.financial_reporting.permissions import P
from app.agents.financial_reporting.services.commentary import CommentaryService
from app.agents.financial_reporting.services.runs import RunService
from app.platform.api.deps import DB, require_agent
from app.platform.services.context import OrgContext

router = APIRouter(tags=["financial reporting: runs"])
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.VIEW))]
Run = Annotated[OrgContext, Depends(require_agent(AGENT, P.RUN))]
Review = Annotated[OrgContext, Depends(require_agent(AGENT, P.EXCEPTION_REVIEW))]
Comment = Annotated[OrgContext, Depends(require_agent(AGENT, P.COMMENTARY_EDIT))]


class Filters(BaseModel):
    branch: str | None = Field(default=None, max_length=50)
    department: str | None = Field(default=None, max_length=50)
    cost_centre: str | None = Field(default=None, max_length=50)
    dimension_1: str | None = Field(default=None, max_length=50)
    dimension_2: str | None = Field(default=None, max_length=50)


class CreateRun(BaseModel):
    dataset_id: uuid.UUID
    comparative_dataset_id: uuid.UUID | None = None
    budget_dataset_id: uuid.UUID | None = None
    asset_register_id: uuid.UUID | None = None
    loan_portfolio_id: uuid.UUID | None = None
    filters: Filters = Field(default_factory=Filters)
    name: str | None = Field(default=None, max_length=150)


@router.post("/runs", status_code=status.HTTP_201_CREATED)
def create(body: CreateRun, ctx: Run, db: DB):
    svc = RunService(db, ctx)
    run = svc.create(dataset_id=body.dataset_id, comparative_dataset_id=body.comparative_dataset_id,
                     budget_dataset_id=body.budget_dataset_id, asset_register_id=body.asset_register_id,
                     loan_portfolio_id=body.loan_portfolio_id, filters=body.filters.model_dump(exclude_none=True),
                     name=body.name)
    return svc.detail(run.id)


@router.get("/runs")
def list_runs(ctx: View, db: DB, limit: Annotated[int, Query(ge=1, le=500)] = 100):
    return RunService(db, ctx).list(limit)


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, ctx: View, db: DB):
    return RunService(db, ctx).detail(run_id)


@router.get("/runs/{run_id}/exceptions")
def exceptions(run_id: uuid.UUID, ctx: View, db: DB,
               severity: Annotated[str | None, Query(pattern="^(high|medium|low)$")] = None,
               category: str | None = None,
               review_status: Annotated[str | None, Query(pattern="^(open|reviewed)$")] = None,
               search: Annotated[str | None, Query(max_length=100)] = None):
    return RunService(db, ctx).exceptions(run_id, severity, category, review_status, search)


class ReviewBody(BaseModel):
    status: Literal["open", "reviewed"]
    note: str = Field(default="", max_length=2000)


@router.post("/runs/{run_id}/exceptions/{exc_id}/review")
def review(run_id: uuid.UUID, exc_id: uuid.UUID, body: ReviewBody, ctx: Review, db: DB):
    return RunService(db, ctx).review(run_id, exc_id, body.note, body.status)


@router.get("/runs/{run_id}/commentary")
def commentary(run_id: uuid.UUID, ctx: View, db: DB):
    return CommentaryService(db, ctx).list(run_id)


class CommentaryBody(BaseModel):
    body: str = Field(max_length=8000)


@router.put("/runs/{run_id}/commentary/{section}")
def save_commentary(run_id: uuid.UUID, section: str, body: CommentaryBody, ctx: Comment, db: DB):
    return CommentaryService(db, ctx).save(run_id, section, body.body)


class FromAiBody(BaseModel):
    analysis_id: uuid.UUID
    overwrite: bool = False


@router.post("/runs/{run_id}/commentary/from-ai")
def commentary_from_ai(run_id: uuid.UUID, body: FromAiBody, ctx: Comment, db: DB):
    return CommentaryService(db, ctx).from_ai(run_id, body.analysis_id, body.overwrite)
