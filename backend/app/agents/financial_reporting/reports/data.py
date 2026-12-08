"""Everything a financial report shows, read from one reporting run (D-109).

Reports are rebuilt from the run's stored results, so the same run always gives the same figures.
Review notes on exceptions and the management commentary can change after the run; they are part
of the report's fingerprint, so a stored report shows whether it is out of date.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.domain.engine import DIMENSION_LABELS
from app.agents.financial_reporting.models import FrException, FrRun
from app.agents.financial_reporting.services.commentary import CommentaryService
from app.agents.financial_reporting.services.runs import RunService, exc_out
from app.platform.deliverables import fingerprint
from app.platform.models import Organisation, User
from app.platform.services.context import OrgContext

AGENT = "financial_reporting"
SUBJECT = "financial_reporting.run"


@dataclass
class Pack:
    run: FrRun
    header: dict
    results: dict
    exceptions: list[dict]
    commentary: list[dict]
    fingerprint: str

    @property
    def preliminary(self) -> bool:
        return (self.run.exception_counts or {}).get("high", 0) > 0

    @property
    def currency(self) -> str:
        return self.run.currency


def period_label(start, end) -> str:
    return f"{start:%d %b %Y} to {end:%d %b %Y}"


def state_fingerprint(db: Session, run: FrRun) -> str:
    """Changes when anything a report shows changes: the run never does; reviews and commentary can."""
    from app.agents.financial_reporting.models import FrCommentary

    reviews = [(str(e.id), e.review_status, e.review_note) for e in db.scalars(
        select(FrException).where(FrException.run_id == run.id).order_by(FrException.seq))]
    comm = [(c.section, c.body, c.origin) for c in db.scalars(
        select(FrCommentary).where(FrCommentary.run_id == run.id).order_by(FrCommentary.section))]
    return fingerprint({"run": run.input_fingerprint, "reviews": reviews, "commentary": comm})


def build_pack(db: Session, ctx: OrgContext, run_id: uuid.UUID) -> Pack:
    svc = RunService(db, ctx)
    run = svc.get(run_id)
    detail = svc.detail(run.id)
    org = db.get(Organisation, run.organisation_id)
    try:
        tz = ZoneInfo(org.time_zone or "Africa/Nairobi")
    except ZoneInfoNotFoundError:
        tz = UTC
    preparer = None
    if ctx.actor and ctx.actor.user_id:
        u = db.get(User, ctx.actor.user_id)
        preparer = u.full_name if u else None
    creator = db.get(User, run.created_by) if run.created_by else None
    counts = run.exception_counts or {}
    rows = db.scalars(select(FrException).where(FrException.run_id == run.id).order_by(FrException.seq)).all()
    names = dict(db.execute(select(User.id, User.full_name).where(
        User.id.in_({e.reviewed_by for e in rows if e.reviewed_by}))).all()) if any(e.reviewed_by for e in rows) else {}
    exceptions = [exc_out(e, names) for e in rows]
    reviewed_high = sum(1 for e in exceptions if e["severity"] == "high" and e["review_status"] == "reviewed")
    if counts.get("high"):
        status = (f"PRELIMINARY: {counts['high']} high-severity validation exception(s) "
                  f"({reviewed_high} reviewed). The statements are shown as calculated; nothing was adjusted.")
    else:
        status = "No high-severity validation exceptions" + (
            f"; {counts.get('medium', 0)} medium and {counts.get('low', 0)} low to note" if counts.get("total") else "")
    filters = ", ".join(f"{DIMENSION_LABELS.get(k, k)} = {v}" for k, v in (run.filters or {}).items())
    rc = org.reporting_config or {}
    header = {
        "organisation": org.name, "organisation_code": org.code, "sample_data": bool(org.is_sample_data),
        "currency": run.currency, "period_start": run.period_start, "period_end": run.period_end,
        "period_label": period_label(run.period_start, run.period_end),
        "comparative_label": (period_label(*(datetime.fromisoformat(run.results["comparative_period"][k]).date()
                                             for k in ("start", "end"))) if run.results.get("comparative_period")
                              else None),
        "prepared_at": datetime.now(UTC).astimezone(tz), "time_zone": org.time_zone, "prepared_by": preparer,
        "run_id": str(run.id), "run_number": run.run_number, "run_name": run.name,
        "run_created_at": run.created_at.astimezone(tz), "run_created_by": creator.full_name if creator else None,
        "template_version": run.template_version, "validation_status": status,
        "exception_counts": counts, "filters": filters or "None (consolidated)",
        "inputs": detail["inputs"], "report_footer": rc.get("report_footer") or "",
    }
    commentary = [c for c in CommentaryService(db, ctx).list(run.id) if c["body"]]
    return Pack(run=run, header=header, results=run.results, exceptions=exceptions, commentary=commentary,
                fingerprint=state_fingerprint(db, run))
