"""Everything a management report shows, read from one monitoring analysis (and optionally one forecast).

Reports are rebuilt from the stored, immutable analysis and forecast, so the same inputs always give the same
figures. Commentary can change; it is part of the report's fingerprint, so a stored report shows whether it is
out of date.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.analyst.domain.common import period_kind
from app.agents.financial_reporting.analyst.models import FaAnalysis, FaCommentary, FaForecast, FaObservation
from app.agents.financial_reporting.analyst.services.commentary import AnalysisCommentaryService
from app.agents.financial_reporting.models import FrException, FrRun
from app.core.errors import NotFound, ValidationFailed
from app.platform.deliverables import fingerprint
from app.platform.models import Organisation, User
from app.platform.services.context import OrgContext

AGENT = "financial_reporting"
SUBJECT = "financial_reporting.analysis"


@dataclass
class Pack:
    analysis: FaAnalysis
    run: FrRun
    header: dict
    results: dict          # the analysis results
    run_results: dict      # the reporting run's results (statements, cash flow)
    commentary: list[dict]
    forecast: FaForecast | None
    tracked: list[dict]
    exceptions: list[dict]
    fingerprint: str

    @property
    def currency(self) -> str:
        return self.run.currency

    @property
    def preliminary(self) -> bool:
        return bool((self.run.exception_counts or {}).get("high"))


def state_fingerprint(db: Session, a: FaAnalysis, forecast_id: uuid.UUID | None) -> str:
    comm = [(c.section, c.body, c.origin) for c in db.scalars(
        select(FaCommentary).where(FaCommentary.analysis_id == a.id).order_by(FaCommentary.section))]
    f = db.get(FaForecast, forecast_id) if forecast_id else None
    return fingerprint({"analysis": a.data_fingerprint, "number": a.analysis_number, "commentary": comm,
                        "forecast": f.input_fingerprint if f else None})


def pick_forecast(db: Session, organisation_id: uuid.UUID, forecast_id: uuid.UUID | None) -> FaForecast | None:
    from app.agents.financial_reporting.analyst.services.data import config_row

    if forecast_id:
        f = db.scalars(select(FaForecast).where(FaForecast.id == forecast_id,
                                                FaForecast.organisation_id == organisation_id)).first()
        if f is None:
            raise NotFound("Forecast not found")
        return f
    row = config_row(db, organisation_id)
    if row and row.monitoring_forecast_id:
        return db.get(FaForecast, row.monitoring_forecast_id)
    return db.scalars(select(FaForecast).where(FaForecast.organisation_id == organisation_id)
                      .order_by(FaForecast.created_at.desc()).limit(1)).first()


def build_pack(db: Session, ctx: OrgContext, analysis_id: uuid.UUID, forecast_id: uuid.UUID | None = None,
               need_forecast: bool = False) -> Pack:
    a = db.scalars(select(FaAnalysis).where(FaAnalysis.id == analysis_id,
                                            FaAnalysis.organisation_id == ctx.organisation_id)).first()
    if a is None:
        raise NotFound("Analysis not found")
    if a.status != "completed":
        raise ValidationFailed("Reports are prepared from a completed analysis")
    run = db.get(FrRun, a.run_id)
    forecast = pick_forecast(db, ctx.organisation_id, forecast_id)
    if need_forecast and forecast is None:
        raise ValidationFailed("This report needs a forecast. Create one under Forecasts & Scenarios first.")
    org = db.get(Organisation, a.organisation_id)
    try:
        tz = ZoneInfo(org.time_zone or "Africa/Nairobi")
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("UTC")
    preparer = db.get(User, ctx.actor.user_id) if ctx.actor and ctx.actor.user_id else None
    start, end = a.period_start, a.period_end
    kind = period_kind(start, end)
    counts = run.exception_counts or {}
    header = {
        "organisation": org.name, "organisation_code": org.code, "sample_data": bool(org.is_sample_data),
        "currency": run.currency, "period_start": start, "period_end": end, "period_kind": kind,
        "period_label": f"{start:%d %b %Y} to {end:%d %b %Y}",
        "prepared_at": datetime.now(UTC).astimezone(tz), "time_zone": org.time_zone,
        "prepared_by": preparer.full_name if preparer else None,
        "analysis_number": a.analysis_number, "analysis_id": str(a.id),
        "analysis_at": a.created_at.astimezone(tz), "run_number": run.run_number, "run_id": str(run.id),
        "run_name": run.name, "template": run.template_version,
        "validation_status": (f"PRELIMINARY: the reporting run has {counts['high']} high-severity validation "
                              "exception(s)." if counts.get("high") else "No high-severity validation exceptions"),
        "forecast": (f"Forecast {forecast.forecast_number} v{forecast.version}: {forecast.name}" if forecast else None),
        "sources": a.results.get("sources"),
    }
    commentary = [c for c in AnalysisCommentaryService(db, ctx).list(a.id) if c["body"]]
    tracked = [{"key": o.key, "status": o.status, "severity": o.severity, "title": o.title,
                "occurrences": o.occurrences, "first_seen": o.created_at.date().isoformat()}
               for o in db.scalars(select(FaObservation).where(FaObservation.organisation_id == a.organisation_id)
                                   .order_by(FaObservation.status, FaObservation.updated_at.desc()).limit(60))]
    exceptions = [{"seq": e.seq, "severity": e.severity, "title": e.title, "category": e.category,
                   "amount": None if e.amount is None else f"{e.amount:.2f}", "review_status": e.review_status}
                  for e in db.scalars(select(FrException).where(FrException.run_id == run.id)
                                      .order_by(FrException.seq).limit(200))]
    return Pack(analysis=a, run=run, header=header, results=a.results, run_results=run.results,
                commentary=commentary, forecast=forecast, tracked=tracked, exceptions=exceptions,
                fingerprint=state_fingerprint(db, a, forecast.id if forecast else None))


def limitations(p: Pack) -> list[str]:
    """Data limitations and assumptions, shown in every report."""
    out = []
    if p.preliminary:
        out.append(p.header["validation_status"] + " Figures are shown as calculated; nothing was adjusted.")
    if p.header["sample_data"]:
        out.append("SAMPLE DATA: synthetic demonstration records only.")
    unver = [k["label"] for k in p.results.get("kpis", []) if k.get("status") == "unverified"]
    if unver:
        out.append("Indicators marked unverified are illustrative calculations, not SASRA returns: "
                   + ", ".join(unver) + ".")
    unavailable = [f"{k['label']} ({k['unavailable']})" for k in p.results.get("kpis", []) if k.get("unavailable")]
    if unavailable:
        out.append("Not available: " + "; ".join(unavailable) + ".")
    b = p.results.get("budget") or {}
    if not b.get("available"):
        out.append(b.get("reason") or "No budget.")
    elif not b.get("full_year"):
        out.append("No full-year budget is imported, so budget utilisation and year-end projections are not shown.")
    cf = p.results.get("cash_flow") or {}
    if not cf.get("prepared"):
        out.append("The statement of cash flows was not prepared: " + "; ".join(cf.get("missing") or []) + ".")
    if p.forecast:
        out.append("Forecast figures are projections from documented assumptions, not actual results.")
        out += p.forecast.limitations[:8]
    if any(c["origin"] in ("ai", "ai_edited") for c in p.commentary):
        out.append("Commentary labelled AI was drafted by an AI model from this analysis and reviewed in the "
                   "application; figures come from the reporting and analysis engines, not from the AI.")
    out.append("Thresholds used for observations are configurable settings: "
               + ", ".join(f"{k} {v}" for k, v in (p.results.get("thresholds") or {}).items()) + ".")
    return out


def report_title(kind_label: str, p: Pack) -> str:
    prefix = {"monthly": "Monthly", "quarterly": "Quarterly", "annual": "Annual"}.get(p.header["period_kind"], "")
    if kind_label.lower().startswith("financial performance") and prefix:
        return f"{prefix} {kind_label.lower()}"
    return kind_label


__all__ = ["AGENT", "SUBJECT", "Pack", "build_pack", "date", "limitations", "report_title", "state_fingerprint"]
