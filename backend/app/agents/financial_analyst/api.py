"""Financial Analyst API, mounted at /api/v1/agents/financial-analyst.

No endpoint returns the API key: settings responses carry only whether a key is set, its source and its last
four characters.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, Response, UploadFile, status
from pydantic import BaseModel, Field

from app.agents.financial_analyst import content as content_mod
from app.agents.financial_analyst.connection import AGENT, Connection
from app.agents.financial_analyst.data_provider import PERIOD_RULES, FinancialDataProvider
from app.agents.financial_analyst.instructions import InstructionService, load_for
from app.agents.financial_analyst.permissions import P
from app.agents.financial_analyst.reports import AnalystReportService
from app.agents.financial_analyst.schedules import FREQUENCIES, ON_UNCHANGED, ScheduleService
from app.agents.financial_analyst.service import STAGES, AnalystService
from app.agents.financial_analyst.uploads import UploadService
from app.platform.api.deps import DB, require_agent
from app.platform.api.upload import read_limited
from app.platform.deliverables import DeliverableService
from app.platform.services.context import OrgContext

router = APIRouter(tags=["financial analyst"])
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.VIEW))]
Run = Annotated[OrgContext, Depends(require_agent(AGENT, P.RUN))]
Upload = Annotated[OrgContext, Depends(require_agent(AGENT, P.UPLOAD))]
Schedule = Annotated[OrgContext, Depends(require_agent(AGENT, P.SCHEDULE))]
Report = Annotated[OrgContext, Depends(require_agent(AGENT, P.REPORT))]
Configure = Annotated[OrgContext, Depends(require_agent(AGENT, P.CONFIGURE))]
Instruct = Annotated[OrgContext, Depends(require_agent(AGENT, P.INSTRUCTIONS))]


# --- overview ---------------------------------------------------------------------------------------------------
@router.get("/status")
def overview(ctx: View, db: DB):
    """Everything the workspace needs on opening: connection, last analysis, data, skills, quick actions."""
    try:
        content = load_for(db, ctx.organisation_id)
        skills = [{**s.summary(), "source": content.sources.get(content.skill_key(s.name))} for s in content.ordered()]
        content_problem = " ".join(content.problems) or None
    except Exception as exc:  # noqa: BLE001 - shown to the user; the rest of the page still works
        skills, content_problem = [], getattr(exc, "message", str(exc))
    return {"connection": Connection(db, ctx).status(), "last_analysis": AnalystService(db, ctx).last(),
            "data": FinancialDataProvider(ctx.organisation_id).catalogue(), "skills": skills,
            "content_problem": content_problem,
            "quick_actions": [{"code": k, "label": v} for k, v in content_mod.QUICK_ACTIONS.items()],
            "period_rules": [{"code": k, "label": v} for k, v in PERIOD_RULES.items()],
            "stages": [{"key": k, "label": label} for k, label in STAGES],
            "frequencies": list(FREQUENCIES), "on_unchanged": list(ON_UNCHANGED)}


@router.get("/skills")
def skills(ctx: View, db: DB):
    content = load_for(db, ctx.organisation_id)
    return {"instructions_sha256": content.instructions_sha256, "skills": [s.summary() for s in content.ordered()]}


@router.get("/data")
def data(ctx: View):
    return FinancialDataProvider(ctx.organisation_id).catalogue()


# --- runs --------------------------------------------------------------------------------------------------------
class Assumption(BaseModel):
    key: str = Field(max_length=60)
    name: str = Field(default="", max_length=150)
    value: float | str | None = None
    unit: str = Field(default="", max_length=30)
    scenario: str = Field(default="base", max_length=60)


class Parameters(BaseModel):
    period_rule: str | None = Field(default=None, max_length=20)
    dataset_id: uuid.UUID | None = None
    horizon_months: int | None = None
    frequency: Literal["monthly", "quarterly", "annual"] | None = None
    scenarios: list[str] | None = Field(default=None, max_length=6)
    upload_ids: list[uuid.UUID] | None = Field(default=None, max_length=10)
    skills: list[str] | None = Field(default=None, max_length=7)
    assumptions: list[Assumption] | None = Field(default=None, max_length=80)


class CreateRun(BaseModel):
    request: str = Field(default="", max_length=4000)
    quick_action: str | None = Field(default=None, max_length=40)
    parameters: Parameters = Field(default_factory=Parameters)


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED)
def create_run(body: CreateRun, ctx: Run, db: DB, background_tasks: BackgroundTasks):
    svc = AnalystService(db, ctx)
    run = svc.submit(background_tasks, request=body.request, quick_action=body.quick_action,
                     parameters=body.parameters.model_dump(mode="json", exclude_none=True))
    return svc.detail(run.id)


@router.get("/runs")
def list_runs(ctx: View, db: DB, status_: Annotated[str | None, Query(alias="status", max_length=30)] = None,
              trigger: Annotated[str | None, Query(max_length=20)] = None,
              search: Annotated[str | None, Query(max_length=100)] = None, schedule_id: uuid.UUID | None = None,
              limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0):
    return AnalystService(db, ctx).list(status=status_, trigger=trigger, search=search, schedule_id=schedule_id,
                                        limit=limit, offset=offset)


@router.get("/runs/compare")
def compare(ctx: View, db: DB, a: uuid.UUID, b: uuid.UUID):
    return AnalystService(db, ctx).compare(a, b)


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, ctx: View, db: DB):
    return AnalystService(db, ctx).detail(run_id)


@router.get("/runs/{run_id}/progress")
def run_progress(run_id: uuid.UUID, ctx: View, db: DB):
    return AnalystService(db, ctx).progress(run_id)


class Rerun(BaseModel):
    request: str | None = Field(default=None, max_length=4000)
    assumptions: list[Assumption] | None = Field(default=None, max_length=80)
    parameters: Parameters | None = None


@router.post("/runs/{run_id}/rerun", status_code=status.HTTP_202_ACCEPTED)
def rerun(run_id: uuid.UUID, body: Rerun, ctx: Run, db: DB, background_tasks: BackgroundTasks):
    svc = AnalystService(db, ctx)
    run = svc.rerun(run_id, request=body.request,
                    assumptions=[a.model_dump() for a in body.assumptions] if body.assumptions is not None else None,
                    parameters=body.parameters.model_dump(mode="json", exclude_none=True) if body.parameters else None,
                    background_tasks=background_tasks)
    return svc.detail(run.id)


class ReportBody(BaseModel):
    kind: Literal["xlsx", "pdf"]


@router.post("/runs/{run_id}/reports", status_code=status.HTTP_201_CREATED)
def generate_report(run_id: uuid.UUID, body: ReportBody, ctx: Report, db: DB):
    run = AnalystService(db, ctx)._get(run_id)
    svc = AnalystReportService(db, ctx)
    row = svc.generate(run, body.kind)
    db.commit()
    return next(r for r in svc.list(run.id) if r["id"] == str(row.id))


@router.get("/runs/{run_id}/reports")
def run_reports(run_id: uuid.UUID, ctx: View, db: DB):
    AnalystService(db, ctx)._get(run_id)
    return AnalystReportService(db, ctx).list(run_id)


@router.get("/reports")
def all_reports(ctx: View, db: DB):
    return AnalystReportService(db, ctx).list()


@router.get("/reports/{report_id}/download")
def download(report_id: uuid.UUID, ctx: Report, db: DB):
    r, data = DeliverableService(db, ctx).download(report_id, AGENT)
    db.commit()
    return Response(content=data, media_type=r.content_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(r.file_name)}",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", "X-Content-SHA256": r.sha256})


# --- uploads -----------------------------------------------------------------------------------------------------
@router.post("/uploads", status_code=status.HTTP_201_CREATED)
async def upload(ctx: Upload, db: DB, file: Annotated[UploadFile, File()],
                 description: Annotated[str | None, Form(max_length=300)] = None):
    data_ = await read_limited(file)
    u = UploadService(db, ctx).upload(file.filename or "upload.csv", data_, description)
    return UploadService.out(u, preview=True)


@router.get("/uploads")
def list_uploads(ctx: View, db: DB):
    return UploadService(db, ctx).list()


@router.get("/uploads/{upload_id}")
def get_upload(upload_id: uuid.UUID, ctx: View, db: DB):
    return UploadService(db, ctx).get(upload_id)


@router.delete("/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_upload(upload_id: uuid.UUID, ctx: Upload, db: DB):
    UploadService(db, ctx).delete(upload_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- schedules ---------------------------------------------------------------------------------------------------
class ScheduleBody(BaseModel):
    name: str = Field(max_length=150)
    request: str = Field(default="", max_length=4000)
    quick_action: str | None = Field(default=None, max_length=40)
    parameters: Parameters = Field(default_factory=Parameters)
    frequency: Literal["once", "daily", "weekly", "monthly"]
    time_of_day: str = Field(max_length=5)
    weekday: int | None = None
    day_of_month: int | None = None
    run_on: str | None = Field(default=None, max_length=10)
    period_rule: str = Field(default="latest", max_length=20)
    on_unchanged: Literal["skip", "monitoring_update"] = "skip"
    enabled: bool = True


def _body(b: ScheduleBody) -> dict:
    d = b.model_dump(mode="json")
    d["parameters"] = b.parameters.model_dump(mode="json", exclude_none=True)
    return d


@router.get("/schedules")
def list_schedules(ctx: View, db: DB):
    return ScheduleService(db, ctx).list()


@router.post("/schedules", status_code=status.HTTP_201_CREATED)
def create_schedule(body: ScheduleBody, ctx: Schedule, db: DB):
    return ScheduleService(db, ctx).create(_body(body))


@router.put("/schedules/{schedule_id}")
def update_schedule(schedule_id: uuid.UUID, body: ScheduleBody, ctx: Schedule, db: DB):
    return ScheduleService(db, ctx).update(schedule_id, _body(body))


class EnabledBody(BaseModel):
    enabled: bool


@router.post("/schedules/{schedule_id}/enabled")
def set_schedule_enabled(schedule_id: uuid.UUID, body: EnabledBody, ctx: Schedule, db: DB):
    return ScheduleService(db, ctx).set_enabled(schedule_id, body.enabled)


@router.delete("/schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(schedule_id: uuid.UUID, ctx: Schedule, db: DB):
    ScheduleService(db, ctx).delete(schedule_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/schedules/{schedule_id}/run-now", status_code=status.HTTP_202_ACCEPTED)
def run_schedule_now(schedule_id: uuid.UUID, ctx: Schedule, db: DB, background_tasks: BackgroundTasks):
    if not ctx.has(P.RUN):
        from app.core.errors import PermissionDenied

        raise PermissionDenied("You do not have permission to run analyses", details={"required": [P.RUN]})
    run = ScheduleService(db, ctx).run_now(schedule_id, background_tasks)
    return AnalystService(db, ctx).detail(run.id)


# --- settings (administrators) -----------------------------------------------------------------------------------
@router.get("/settings")
def get_settings_(ctx: View, db: DB):
    conn = Connection(db, ctx)
    return {**conn.status(), "can_configure": ctx.has(P.CONFIGURE), "usage": conn.usage()}


class SettingsBody(BaseModel):
    enabled: bool | None = None
    model: str | None = Field(default=None, max_length=100)


@router.put("/settings")
def update_settings(body: SettingsBody, ctx: Configure, db: DB):
    return Connection(db, ctx).update(enabled=body.enabled, model=body.model)


class KeyBody(BaseModel):
    api_key: str = Field(min_length=20, max_length=300)


@router.put("/settings/api-key")
def set_api_key(body: KeyBody, ctx: Configure, db: DB):
    return Connection(db, ctx).set_key(body.api_key)


@router.delete("/settings/api-key")
def clear_api_key(ctx: Configure, db: DB):
    return Connection(db, ctx).clear_key()


@router.post("/settings/test")
def test_connection(ctx: Configure, db: DB):
    return Connection(db, ctx).test()


# --- instructions and skills (read: everyone; edit: administrators) ----------------------------------------------
# File keys are "instructions" or "skills/<name>"; they are passed as a query parameter to keep the slash.
Key = Annotated[str, Query(min_length=3, max_length=80, pattern=r"^(instructions|skills/[a-z0-9][a-z0-9-]{1,60})$")]


@router.get("/instructions")
def list_instructions(ctx: View, db: DB):
    return {**InstructionService(db, ctx).list(), "can_edit": ctx.has(P.INSTRUCTIONS)}


@router.get("/instructions/file")
def get_instruction(ctx: View, db: DB, key: Key):
    return InstructionService(db, ctx).get(key)


@router.get("/instructions/history")
def instruction_history(ctx: View, db: DB, key: Key):
    return InstructionService(db, ctx).history(key)


@router.get("/instructions/version")
def instruction_version(ctx: View, db: DB, key: Key, version: Annotated[int, Query(ge=1)]):
    return InstructionService(db, ctx).version(key, version)


class DraftBody(BaseModel):
    key: str = Field(max_length=80, pattern=r"^(instructions|skills/[a-z0-9][a-z0-9-]{1,60})$")
    content: str = Field(max_length=100_000)


@router.post("/instructions/check")
def check_instruction(body: DraftBody, ctx: View, db: DB):
    return InstructionService(db, ctx).check(body.key, body.content)


class PreviewBody(BaseModel):
    request: str = Field(default="", max_length=4000)
    quick_action: str | None = Field(default=None, max_length=40)
    draft_key: str | None = Field(default=None, max_length=80, pattern=r"^(instructions|skills/[a-z0-9][a-z0-9-]{1,60})$")
    draft: str | None = Field(default=None, max_length=100_000)


@router.post("/instructions/preview")
def preview_instruction(body: PreviewBody, ctx: View, db: DB):
    return InstructionService(db, ctx).preview(body.request, body.quick_action, body.draft_key, body.draft)


class SaveBody(DraftBody):
    note: str = Field(max_length=300)
    base_version: int | None = Field(default=None, ge=0)


@router.put("/instructions/file")
def save_instruction(body: SaveBody, ctx: Instruct, db: DB):
    return InstructionService(db, ctx).save(body.key, body.content, body.note, body.base_version)


class RestoreBody(BaseModel):
    key: str = Field(max_length=80, pattern=r"^(instructions|skills/[a-z0-9][a-z0-9-]{1,60})$")
    version: int = Field(ge=1)
    note: str | None = Field(default=None, max_length=300)


@router.post("/instructions/restore")
def restore_instruction(body: RestoreBody, ctx: Instruct, db: DB):
    return InstructionService(db, ctx).restore(body.key, body.version, body.note)


class KeyNoteBody(BaseModel):
    key: str = Field(max_length=80, pattern=r"^(instructions|skills/[a-z0-9][a-z0-9-]{1,60})$")
    note: str | None = Field(default=None, max_length=300)


@router.post("/instructions/reset")
def reset_instruction(body: KeyNoteBody, ctx: Instruct, db: DB):
    return InstructionService(db, ctx).reset(body.key, body.note)


class NewSkillBody(BaseModel):
    name: str = Field(max_length=61)
    title: str = Field(default="", max_length=120)
    note: str | None = Field(default=None, max_length=300)


@router.post("/instructions/skills", status_code=status.HTTP_201_CREATED)
def create_skill(body: NewSkillBody, ctx: Instruct, db: DB):
    return InstructionService(db, ctx).create_skill(body.name, body.title, body.note)


@router.post("/instructions/remove")
def remove_skill(body: KeyNoteBody, ctx: Instruct, db: DB):
    return InstructionService(db, ctx).delete_skill(body.key, body.note)
