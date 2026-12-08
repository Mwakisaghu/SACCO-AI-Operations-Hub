"""Financial Analyst API, mounted with the Financial Reporting agent at /api/v1/agents/financial-reporting/analyst."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from pydantic import BaseModel, Field

from app.agents.financial_reporting.analyst.domain import kpis as kpi_mod
from app.agents.financial_reporting.analyst.models import FaSettings
from app.agents.financial_reporting.analyst.services import data
from app.agents.financial_reporting.analyst.services.analysis import compare_runs, series, snapshot
from app.agents.financial_reporting.analyst.services.commentary import AnalysisCommentaryService
from app.agents.financial_reporting.analyst.services.forecasts import ForecastService, monitoring_summary
from app.agents.financial_reporting.analyst.services.monitoring import MonitoringService
from app.agents.financial_reporting.analyst.services.reports import KINDS, AnalystReportService
from app.agents.financial_reporting.domain.template import line_index
from app.agents.financial_reporting.ingestion import AGENT
from app.agents.financial_reporting.permissions import P
from app.agents.financial_reporting.services.templates import current_template
from app.core.errors import ValidationFailed
from app.platform.api.deps import DB, require_agent
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext

router = APIRouter(prefix="/analyst", tags=["financial reporting: financial analyst"])
View = Annotated[OrgContext, Depends(require_agent(AGENT, P.ANALYST_VIEW))]
Run = Annotated[OrgContext, Depends(require_agent(AGENT, P.ANALYST_RUN))]
Manage = Annotated[OrgContext, Depends(require_agent(AGENT, P.ANALYST_MANAGE))]


# --- dashboard ------------------------------------------------------------------------------------------------------
@router.get("/overview")
def overview(ctx: View, db: DB):
    """Everything the Financial Intelligence Dashboard shows. All figures come from stored analyses, runs and
    forecasts; nothing is estimated here."""
    mon = MonitoringService(db, ctx)
    st = mon.status()
    last = mon._last()
    fsvc = ForecastService(db, ctx)
    watched = mon._watched_forecast()
    latest_fc = watched
    if latest_fc is None:
        rows = fsvc.list()
        latest_fc = fsvc.get(uuid.UUID(rows[0]["id"])) if rows else None
    forecast = None
    if latest_fc is not None:
        sc = latest_fc.results.get("scenarios") or {}
        forecast = {**fsvc.brief(latest_fc, watched=watched.id if watched else None),
                    "scenarios": {code: {"name": next((s["name"] for s in latest_fc.scenarios if s["code"] == code), code),
                                         "summary": p["summary"],
                                         "periods": [{"label": x["label"], "end": x["end"], **x["key"],
                                                      "liquidity": x["kpis"].get("liquidity")} for x in p["periods"]]}
                                  for code, p in sc.items()},
                    "assumptions": [{k: a[k] for k in ("code", "label", "unit", "value", "source")}
                                    for a in latest_fc.base_assumptions]}
    return {"monitoring": st, "analysis": mon.detail(last.id) if last else None,
            "trend": series(db, ctx.organisation_id), "forecast": forecast,
            "observations": mon.observations("open")}


# --- analyses -------------------------------------------------------------------------------------------------------
@router.post("/analyses", status_code=status.HTTP_202_ACCEPTED)
def run_analysis(ctx: Run, db: DB, background_tasks: BackgroundTasks):
    """Run a monitoring analysis now (queued on the job runner). Returns the operation run; the analysis appears
    when it completes (immediately with JOB_MODE=inline)."""
    run = MonitoringService(db, ctx).queue("manual", background_tasks)
    db.refresh(run)
    return {"operation_run_id": str(run.id), "status": run.status, "summary": run.summary, "error": run.error}


@router.get("/analyses")
def analyses(ctx: View, db: DB, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    return MonitoringService(db, ctx).list(limit)


@router.get("/analyses/{analysis_id}")
def analysis(analysis_id: uuid.UUID, ctx: View, db: DB):
    return MonitoringService(db, ctx).detail(analysis_id)


@router.get("/observations")
def observations(ctx: View, db: DB, status_: Annotated[str | None, Query(alias="status",
                                                                         pattern="^(open|resolved)$")] = None):
    return MonitoringService(db, ctx).observations(status_)


@router.get("/runs/{run_id}/analysis")
def run_analysis_view(run_id: uuid.UUID, ctx: View, db: DB):
    """The deterministic analysis of any reporting run, computed on request (not stored)."""
    run = data.get_run(db, ctx.organisation_id, run_id)
    return snapshot(db, ctx.organisation_id, run)


@router.get("/trend")
def trend(ctx: View, db: DB):
    return series(db, ctx.organisation_id)


@router.get("/compare")
def compare(run_a: uuid.UUID, run_b: uuid.UUID, ctx: View, db: DB):
    return compare_runs(db, ctx.organisation_id, data.get_run(db, ctx.organisation_id, run_a),
                        data.get_run(db, ctx.organisation_id, run_b))


# --- commentary -----------------------------------------------------------------------------------------------------
class CommentaryBody(BaseModel):
    body: str = Field(max_length=8000)


class FromAiBody(BaseModel):
    ai_analysis_id: uuid.UUID
    overwrite: bool = False


@router.get("/analyses/{analysis_id}/commentary")
def commentary(analysis_id: uuid.UUID, ctx: View, db: DB):
    return AnalysisCommentaryService(db, ctx).list(analysis_id)


@router.put("/analyses/{analysis_id}/commentary/{section}")
def save_commentary(analysis_id: uuid.UUID, section: str, body: CommentaryBody, ctx: Run, db: DB):
    return AnalysisCommentaryService(db, ctx).save(analysis_id, section, body.body)


@router.post("/analyses/{analysis_id}/commentary/from-ai")
def commentary_from_ai(analysis_id: uuid.UUID, body: FromAiBody, ctx: Run, db: DB):
    return AnalysisCommentaryService(db, ctx).from_ai(analysis_id, body.ai_analysis_id, body.overwrite)


# --- monitoring -----------------------------------------------------------------------------------------------------
@router.get("/monitoring")
def monitoring(ctx: View, db: DB):
    return MonitoringService(db, ctx).status()


class ScheduleBody(BaseModel):
    enabled: bool
    frequency: Literal["daily", "weekly", "monthly"]
    time_of_day: str = Field(pattern=r"^\d{2}:\d{2}$")
    weekday: int = Field(default=0, ge=0, le=6)
    day_of_month: int = Field(default=1, ge=1, le=28)


@router.put("/monitoring/schedule")
def save_schedule(body: ScheduleBody, ctx: Manage, db: DB):
    return MonitoringService(db, ctx).save_schedule(**body.model_dump())


# --- indicators -----------------------------------------------------------------------------------------------------
@router.get("/kpi-definitions")
def kpi_definitions(ctx: View, db: DB):
    defs, customised = data.kpi_definitions(db, ctx.organisation_id)
    return {"definitions": defs, "customised": customised, "defaults": kpi_mod.default_kpis()}


class KpiBody(BaseModel):
    definitions: list[dict] = Field(min_length=1, max_length=60)
    reason: str | None = Field(default=None, max_length=500)


def _save_kpis(db, ctx: OrgContext, defs: list[dict] | None, reason: str | None) -> dict:
    row = data.config_row(db, ctx.organisation_id)
    if row is None:
        row = FaSettings(organisation_id=ctx.organisation_id)
        db.add(row)
    before = row.kpis
    row.kpis, row.updated_by = defs, ctx.actor.user_id
    AuditService(db).record("financial_reporting.kpi_definitions_saved", actor=ctx.actor,
                            organisation_id=ctx.organisation_id, entity_type="fa_settings", entity_id=ctx.organisation_id,
                            details={"before": before, "after": defs, "reason": reason})
    db.commit()
    d, customised = data.kpi_definitions(db, ctx.organisation_id)
    return {"definitions": d, "customised": customised, "defaults": kpi_mod.default_kpis()}


@router.put("/kpi-definitions")
def save_kpi_definitions(body: KpiBody, ctx: Manage, db: DB):
    template, _ = current_template(db, ctx.organisation_id)
    problems = kpi_mod.kpi_problems(body.definitions, set(line_index(template)))
    if problems:
        raise ValidationFailed("The indicator definitions have problems: " + "; ".join(problems[:10]))
    return _save_kpis(db, ctx, body.definitions, body.reason)


@router.post("/kpi-definitions/reset")
def reset_kpi_definitions(ctx: Manage, db: DB):
    return _save_kpis(db, ctx, None, "Reset to the built-in definitions")


# --- forecasts ------------------------------------------------------------------------------------------------------
class ScenarioSpec(BaseModel):
    code: str | None = Field(default=None, max_length=30, pattern=r"^[a-z0-9_]+$")
    name: str | None = Field(default=None, max_length=80)
    preset: Literal["base", "optimistic", "pessimistic"] = "base"
    description: str | None = Field(default=None, max_length=400)
    adjustments: list[list] | None = None
    overrides: dict[str, str | float | int] = Field(default_factory=dict)


class ForecastBody(BaseModel):
    name: str | None = Field(default=None, max_length=150)
    base_run_id: uuid.UUID | None = None
    frequency: Literal["monthly", "quarterly", "annual"] = "monthly"
    periods: int = Field(default=12, ge=1, le=36)
    basis: Literal["actual", "budget"] = "actual"
    base_overrides: dict[str, str | float | int] = Field(default_factory=dict)
    scenarios: list[ScenarioSpec] | None = Field(default=None, max_length=6)
    note: str | None = Field(default=None, max_length=500)


def _spec(body) -> list[dict] | None:
    return [s.model_dump(exclude_none=True) for s in body.scenarios] if body.scenarios is not None else None


@router.get("/forecasts")
def forecasts(ctx: View, db: DB):
    return ForecastService(db, ctx).list()


@router.post("/forecasts/preview")
def preview_forecast(body: ForecastBody, ctx: Run, db: DB):
    return ForecastService(db, ctx).preview(base_run_id=body.base_run_id, frequency=body.frequency,
                                            periods=body.periods, basis=body.basis,
                                            base_overrides=body.base_overrides, scenarios=_spec(body))


@router.post("/forecasts", status_code=status.HTTP_201_CREATED)
def create_forecast(body: ForecastBody, ctx: Run, db: DB):
    svc = ForecastService(db, ctx)
    f = svc.create(name=body.name, base_run_id=body.base_run_id, frequency=body.frequency, periods=body.periods,
                   basis=body.basis, base_overrides=body.base_overrides, scenarios=_spec(body), note=body.note)
    return svc.detail(f.id)


@router.get("/forecasts/{forecast_id}")
def forecast(forecast_id: uuid.UUID, ctx: View, db: DB):
    return ForecastService(db, ctx).detail(forecast_id)


class ReviseBody(BaseModel):
    name: str | None = Field(default=None, max_length=150)
    frequency: Literal["monthly", "quarterly", "annual"] | None = None
    periods: int | None = Field(default=None, ge=1, le=36)
    basis: Literal["actual", "budget"] | None = None
    base_overrides: dict[str, str | float | int] | None = None
    scenarios: list[ScenarioSpec] | None = Field(default=None, max_length=6)
    note: str | None = Field(default=None, max_length=500)
    rebase_to_latest: bool = False


@router.post("/forecasts/{forecast_id}/revise", status_code=status.HTTP_201_CREATED)
def revise_forecast(forecast_id: uuid.UUID, body: ReviseBody, ctx: Run, db: DB):
    svc = ForecastService(db, ctx)
    f = svc.revise(forecast_id, base_overrides=body.base_overrides, scenarios=_spec(body), name=body.name,
                   frequency=body.frequency, periods=body.periods, basis=body.basis, note=body.note,
                   rebase_to_latest=body.rebase_to_latest)
    return svc.detail(f.id)


class WatchBody(BaseModel):
    forecast_id: uuid.UUID | None


@router.put("/forecast-watch")
def watch_forecast(body: WatchBody, ctx: Manage, db: DB):
    out = ForecastService(db, ctx).watch(body.forecast_id)
    f = MonitoringService(db, ctx)._watched_forecast()
    return {**out, "summary": monitoring_summary(f)}


# --- reports --------------------------------------------------------------------------------------------------------
@router.get("/report-kinds")
def report_kinds(ctx: View):
    from app.agents.financial_reporting.analyst.services.reports import FORECAST_KINDS

    return [{"kind": k, "label": v, "needs_forecast": k in FORECAST_KINDS} for k, v in KINDS.items()]


class ReportBody(BaseModel):
    kind: str
    forecast_id: uuid.UUID | None = None


@router.post("/analyses/{analysis_id}/reports", status_code=status.HTTP_201_CREATED)
def generate_report(analysis_id: uuid.UUID, body: ReportBody, ctx: Run, db: DB):
    svc = AnalystReportService(db, ctx)
    return svc.out(svc.generate(analysis_id, body.kind, body.forecast_id))


@router.get("/analyses/{analysis_id}/reports")
def analysis_reports(analysis_id: uuid.UUID, ctx: View, db: DB):
    return AnalystReportService(db, ctx).history(analysis_id)


@router.get("/reports")
def all_reports(ctx: View, db: DB, limit: Annotated[int, Query(ge=1, le=500)] = 100):
    return AnalystReportService(db, ctx).history(limit=limit)
