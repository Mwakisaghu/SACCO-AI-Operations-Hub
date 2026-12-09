"""Continuous financial monitoring (D-126).

One monitoring analysis:

1. finds the latest accepted actual dataset and reuses the reporting run whose inputs are identical, or creates
   one with the inputs a person would choose (comparative, budget, register and portfolio for the period) and
   the saved mappings and template;
2. fingerprints everything the analysis depends on (the run's inputs, indicator definitions, thresholds and
   the watched forecast). When it matches the last completed analysis there is nothing new: the check is
   recorded as `no_new_data` and no observation changes;
3. otherwise runs the deterministic analysis, compares the observations with the open ones (new, continuing,
   worsened or improved, resolved), stores an immutable analysis and, when AI is available and switched on,
   drafts commentary (labelled AI) that people can edit;
4. sends an email alert for new high-severity risks when the organisation has switched alerts on and the server
   has SMTP configured.

Schedules (daily, weekly, monthly, in the organisation's time zone) and "analyse newly imported data" are
queued by the platform scheduler as operation runs, so they use the existing job runner.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.analyst.models import (
    FaAnalysis,
    FaCommentary,
    FaForecast,
    FaObservation,
    FaSchedule,
)
from app.agents.financial_reporting.analyst.services import data
from app.agents.financial_reporting.analyst.services.analysis import ANALYST_VERSION, series, snapshot
from app.agents.financial_reporting.analyst.services.forecasts import monitoring_summary
from app.agents.financial_reporting.models import FrRun
from app.agents.financial_reporting.services.runs import RunService
from app.core.config import get_settings
from app.core.errors import NotFound, ValidationFailed
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.platform.deliverables import fingerprint
from app.platform.models import OperationRun, Organisation, Role, User, UserOrganisation
from app.platform.services.agent_service import AgentService
from app.platform.services.audit_service import AuditService
from app.platform.services.context import Actor, OrgContext

log = get_logger("financial_analyst")
AGENT = "financial_reporting"
JOB = "fa_monitoring"
FREQUENCIES = ("daily", "weekly", "monthly")
SEV = {"high": 0, "medium": 1, "low": 2}
COMMENTARY_TASK = "analysis_commentary"


def _tz(db: Session, organisation_id: uuid.UUID) -> ZoneInfo:
    org = db.get(Organisation, organisation_id)
    try:
        return ZoneInfo(org.time_zone) if org and org.time_zone else ZoneInfo("UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def next_run(s: FaSchedule, after: datetime, tz: ZoneInfo) -> datetime:
    """The first scheduled moment strictly after `after`, in UTC."""
    hh, mm = (int(x) for x in s.time_of_day.split(":"))
    local = after.astimezone(tz)
    day = local.date()
    for i in range(400):
        cand_day = day + timedelta(days=i)
        if s.frequency == "weekly" and cand_day.weekday() != s.weekday:
            continue
        if s.frequency == "monthly" and cand_day.day != s.day_of_month:
            continue
        cand = datetime(cand_day.year, cand_day.month, cand_day.day, hh, mm, tzinfo=tz)
        if cand > local:
            return cand.astimezone(UTC)
    raise ValidationFailed("Could not work out the next scheduled time")


def context_for(db: Session, organisation_id: uuid.UUID, user_id: uuid.UUID | None) -> OrgContext:
    """The context a background analysis runs in: the given member of the organisation."""
    if user_id is None:
        raise ValidationFailed("No member to run the analysis as. Set up monitoring again.")
    row = db.execute(select(User, Role.code).join(UserOrganisation, UserOrganisation.user_id == User.id)
                     .join(Role, Role.id == UserOrganisation.role_id)
                     .where(User.id == user_id, UserOrganisation.organisation_id == organisation_id,
                            UserOrganisation.is_active.is_(True), User.is_active.is_(True))).first()
    if row is None:
        raise ValidationFailed("The member who set up monitoring is no longer active in the organisation. "
                               "Save the schedule again as an active member.")
    user, role = row
    return OrgContext(Actor(user.id, user.email, None), organisation_id, role)


class MonitoringService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    @property
    def org(self) -> uuid.UUID:
        return self.ctx.organisation_id

    # -- the analysis -----------------------------------------------------------------------------------------
    def _run_for_latest_data(self, automatic: bool) -> tuple[FrRun | None, str | None, bool]:
        """(run, message, created). Reuses a run with identical inputs. An automatic analysis only creates a
        run when every account with figures in the dataset is mapped, so half-configured data never produces
        runs nobody asked for."""
        ds = data.latest_actual_dataset(self.db, self.org)
        if ds is None:
            return None, "No accounting data has been imported yet. Import a trial balance or G/L entries.", False
        inputs = data.auto_inputs(self.db, self.org, ds)
        svc = RunService(self.db, self.ctx)
        plan = svc.plan(**inputs)
        existing = self.db.scalars(select(FrRun).where(FrRun.organisation_id == self.org,
                                                       FrRun.input_fingerprint == plan["fingerprint"])
                                   .order_by(FrRun.run_number.desc()).limit(1)).first()
        if existing is not None:
            return existing, None, False
        if automatic:
            unmapped = data.unmapped_accounts(self.db, ds, plan["cur_map"])
            if unmapped:
                return None, (f"{len(unmapped)} account(s) with figures in {ds.label} are not mapped to report lines "
                              f"({', '.join(unmapped[:5])}{'…' if len(unmapped) > 5 else ''}). Map them in Account "
                              "Mapping; the next analysis will include the new data."), False
        run = svc.create(**inputs, name=f"{ds.label} (financial analyst)")
        return run, None, True

    def _fingerprint(self, run: FrRun, forecast: FaForecast | None) -> str:
        defs, _ = data.kpi_definitions(self.db, self.org)
        t = data.thresholds(self.db, self.org)
        return fingerprint({"version": ANALYST_VERSION, "run": run.input_fingerprint, "kpis": defs,
                            "thresholds": {k: str(v) for k, v in t.__dict__.items()},
                            "forecast": f.input_fingerprint if (f := forecast) else None})

    def _last(self, status: str | None = "completed") -> FaAnalysis | None:
        q = select(FaAnalysis).where(FaAnalysis.organisation_id == self.org)
        if status:
            q = q.where(FaAnalysis.status == status)
        return self.db.scalars(q.order_by(FaAnalysis.analysis_number.desc()).limit(1)).first()

    def _watched_forecast(self) -> FaForecast | None:
        row = data.config_row(self.db, self.org)
        return self.db.get(FaForecast, row.monitoring_forecast_id) if row and row.monitoring_forecast_id else None

    def analyse(self, trigger: str = "manual", operation_run_id: uuid.UUID | None = None,
                ai_commentary: bool | None = None) -> FaAnalysis:
        if trigger not in ("manual", "scheduled", "new_data", "cli"):
            raise ValidationFailed("Unknown trigger")
        # One analysis at a time per organisation (numbering and observation tracking).
        self.db.execute(select(Organisation.id).where(Organisation.id == self.org).with_for_update())
        number = (self.db.scalar(select(func.max(FaAnalysis.analysis_number))
                                 .where(FaAnalysis.organisation_id == self.org)) or 0) + 1
        last = self._last()
        run, message, created = self._run_for_latest_data(automatic=trigger in ("scheduled", "new_data"))
        base = {"organisation_id": self.org, "analysis_number": number, "trigger": trigger,
                "previous_analysis_id": last.id if last else None, "operation_run_id": operation_run_id,
                "created_by": self.ctx.actor.user_id}
        if run is None:
            a = FaAnalysis(**base, status="not_possible", message=message, results={}, summary={})
            return self._save(a, {"status": "not_possible"})
        forecast = self._watched_forecast()
        fp = self._fingerprint(run, forecast)
        if last is not None and last.data_fingerprint == fp:
            a = FaAnalysis(**base, status="no_new_data", run_id=run.id, data_fingerprint=fp,
                           period_start=run.period_start, period_end=run.period_end,
                           message=(f"No new data since analysis {last.analysis_number} "
                                    f"({last.created_at:%d %b %Y %H:%M} UTC). Nothing was re-analysed and no "
                                    "observation changed."),
                           results={"last_completed_analysis": last.analysis_number}, summary={})
            return self._save(a, {"status": "no_new_data", "run": run.run_number})
        results = snapshot(self.db, self.org, run, monitoring_summary(forecast))
        results["series"] = series(self.db, self.org)
        results["run_created_by_analyst"] = created
        changes = self._track(results["observations"], number)
        results["changes"] = changes
        counts = {"new": len(changes["new"]), "continuing": len(changes["continuing"]),
                  "resolved": len(changes["resolved"]),
                  "risks": sum(1 for o in results["observations"] if o["direction"] == "risk"),
                  "positive": sum(1 for o in results["observations"] if o["direction"] == "positive"),
                  "high": sum(1 for o in results["observations"] if o["severity"] == "high"
                              and o["direction"] != "positive")}
        f = results["figures"]
        summary = {**counts, "net_surplus": (f.get("net_surplus") or {}).get("current"),
                   "total_assets": (f.get("total_assets") or {}).get("current"),
                   "cash": (f.get("cash") or {}).get("current"), "run_number": run.run_number,
                   "preliminary": bool((run.exception_counts or {}).get("high"))}
        msg = (f"Analysed run {run.run_number} ({run.period_start:%d %b %Y} to {run.period_end:%d %b %Y})"
               f"{' (created for this analysis)' if created else ''}: {counts['new']} new, {counts['continuing']} "
               f"continuing and {counts['resolved']} resolved observation(s).")
        a = FaAnalysis(**base, status="completed", run_id=run.id, data_fingerprint=fp, period_start=run.period_start,
                       period_end=run.period_end, message=msg, results=results, summary=summary)
        a = self._save(a, {"status": "completed", "run": run.run_number, **counts}, changes=changes)
        self._after(a, ai_commentary)
        return a

    def _track(self, current: list[dict], number: int) -> dict:
        """Compare with the open observations. Database rows are updated in _save once the analysis exists."""
        open_rows = {o.key: o for o in self.db.scalars(select(FaObservation).where(
            FaObservation.organisation_id == self.org, FaObservation.status == "open"))}
        cur = {o["key"]: o for o in current}
        out = {"new": [], "continuing": [], "resolved": []}
        for key, o in cur.items():
            row = open_rows.get(key)
            if row is None:
                out["new"].append(key)
            else:
                change = ("worsened" if SEV[o["severity"]] < SEV[row.severity] else
                          "improved" if SEV[o["severity"]] > SEV[row.severity] else "unchanged")
                out["continuing"].append({"key": key, "change": change, "since": row.first_analysis_id and
                                          str(row.first_analysis_id)})
        out["resolved"] = [k for k in open_rows if k not in cur]
        self._pending = (cur, open_rows)
        return out

    def _save(self, a: FaAnalysis, audit: dict, changes: dict | None = None) -> FaAnalysis:
        self.db.add(a)
        self.db.flush()
        if changes is not None:
            cur, open_rows = self._pending
            at = datetime.now(UTC).isoformat()
            for key in changes["new"]:
                o = cur[key]
                self.db.add(FaObservation(organisation_id=self.org, key=key, status="open", category=o["category"],
                                          direction=o["direction"], severity=o["severity"], title=o["title"],
                                          detail=o["detail"], evidence=o["evidence"], first_analysis_id=a.id,
                                          last_analysis_id=a.id, occurrences=1,
                                          history=[{"analysis": a.analysis_number, "severity": o["severity"],
                                                    "detail": o["detail"], "at": at, "change": "new"}]))
            for c in changes["continuing"]:
                o, row = cur[c["key"]], open_rows[c["key"]]
                row.severity, row.title, row.detail, row.evidence = o["severity"], o["title"], o["detail"], o["evidence"]
                row.last_analysis_id, row.occurrences = a.id, row.occurrences + 1
                row.history = [*row.history, {"analysis": a.analysis_number, "severity": o["severity"],
                                              "detail": o["detail"], "at": at, "change": c["change"]}][-50:]
            for key in changes["resolved"]:
                row = open_rows[key]
                row.status, row.resolved_analysis_id = "resolved", a.id
                row.history = [*row.history, {"analysis": a.analysis_number, "at": at, "change": "resolved"}][-50:]
        AuditService(self.db).record("financial_reporting.analysis", actor=self.ctx.actor, organisation_id=self.org,
                                     entity_type="fa_analysis", entity_id=a.id,
                                     details={"number": a.analysis_number, "trigger": a.trigger, **audit})
        self.db.commit()
        log.info("financial_analysis", organisation=str(self.org), number=a.analysis_number, status=a.status)
        return a

    def _after(self, a: FaAnalysis, ai_commentary: bool | None) -> None:
        """AI commentary and alerts. Failures here never undo or fail the analysis."""
        st = data.analyst_settings(self.db, self.org)
        if ai_commentary if ai_commentary is not None else bool(st.get("ai_commentary")):
            try:
                self.draft_commentary(a.id)
            except Exception as exc:  # noqa: BLE001 - AI is optional
                log.info("analysis_commentary_skipped", reason=str(getattr(exc, "message", exc))[:200])
        if st.get("email_alerts"):
            try:
                self.alert(a)
            except Exception as exc:  # noqa: BLE001 - alerts are best effort and audited
                log.error("analysis_alert_failed", error=str(exc)[:300])

    def draft_commentary(self, analysis_id: uuid.UUID) -> bool:
        """Ask the AI for commentary on a completed analysis and copy it into empty commentary sections."""
        from app.agents.financial_reporting.analyst.services.commentary import AnalysisCommentaryService
        from app.platform.ai.service import AIService

        svc = AIService(self.db, self.ctx)
        ok, _ = svc.availability()
        if not ok:
            return False
        row = svc.run(AGENT, COMMENTARY_TASK, analysis_id)
        if row.status != "completed":
            return False
        AnalysisCommentaryService(self.db, self.ctx).from_ai(analysis_id, row.id, overwrite=False)
        return True

    def alert(self, a: FaAnalysis) -> int:
        new = set((a.results.get("changes") or {}).get("new") or [])
        items = [o for o in a.results.get("observations") or [] if o["key"] in new and o["severity"] == "high"
                 and o["direction"] == "risk"]
        if not items:
            return 0
        s = get_settings()
        admins = self.db.scalars(select(User.email).join(UserOrganisation, UserOrganisation.user_id == User.id)
                                 .join(Role, Role.id == UserOrganisation.role_id)
                                 .where(UserOrganisation.organisation_id == self.org, Role.code == "administrator",
                                        UserOrganisation.is_active.is_(True), User.is_active.is_(True))).all()
        org = self.db.get(Organisation, self.org)
        sent = 0
        if s.email_backend == "smtp" and admins:
            from app.platform.services.notifications import SmtpNotifier

            msg = EmailMessage()
            msg["Subject"] = f"{org.name}: {len(items)} new financial risk(s) in analysis {a.analysis_number}"
            msg["From"], msg["To"] = s.smtp_from, ", ".join(admins)
            body = [(f"The financial analyst found {len(items)} new high-severity observation(s) for "
                     f"{a.period_start:%d %b %Y} to {a.period_end:%d %b %Y}:"), ""]
            body += [f"- {o['title']}: {o['detail']}" for o in items]
            body += ["", ("Figures come from the reporting engine. Open Financial Reporting > Financial "
                          "Intelligence for the evidence.")]
            msg.set_content("\n".join(body))
            SmtpNotifier(s).send(msg)
            sent = len(admins)
        AuditService(self.db).record("financial_reporting.analysis_alert", actor=self.ctx.actor,
                                     organisation_id=self.org, entity_type="fa_analysis", entity_id=a.id,
                                     details={"observations": [o["key"] for o in items], "recipients": sent,
                                              "delivered": sent > 0,
                                              "reason": None if sent else "SMTP is not configured or no administrators"})
        self.db.commit()
        return sent

    # -- queries ------------------------------------------------------------------------------------------------
    def get(self, analysis_id: uuid.UUID) -> FaAnalysis:
        a = self.db.scalars(select(FaAnalysis).where(FaAnalysis.id == analysis_id,
                                                     FaAnalysis.organisation_id == self.org)).first()
        if a is None:
            raise NotFound("Analysis not found")
        return a

    def brief(self, a: FaAnalysis, names: dict | None = None) -> dict:
        names = names if names is not None else self._names([a.created_by])
        run = self.db.get(FrRun, a.run_id) if a.run_id else None
        return {"id": str(a.id), "number": a.analysis_number, "trigger": a.trigger, "status": a.status,
                "message": a.message, "period_start": a.period_start.isoformat() if a.period_start else None,
                "period_end": a.period_end.isoformat() if a.period_end else None,
                "run": {"id": str(run.id), "number": run.run_number} if run else None, "summary": a.summary,
                "created_at": a.created_at.isoformat(), "created_by": names.get(a.created_by)}

    def list(self, limit: int = 50) -> list[dict]:
        rows = self.db.scalars(select(FaAnalysis).where(FaAnalysis.organisation_id == self.org)
                               .order_by(FaAnalysis.analysis_number.desc()).limit(limit)).all()
        names = self._names([r.created_by for r in rows])
        return [self.brief(r, names) for r in rows]

    def detail(self, analysis_id: uuid.UUID) -> dict:
        a = self.get(analysis_id)
        return {**self.brief(a), "results": a.results, "data_fingerprint": a.data_fingerprint}

    def observations(self, status: str | None = None) -> list[dict]:
        q = select(FaObservation).where(FaObservation.organisation_id == self.org)
        if status:
            q = q.where(FaObservation.status == status)
        rows = self.db.scalars(q.order_by(FaObservation.status, FaObservation.updated_at.desc())).all()
        nums = dict(self.db.execute(select(FaAnalysis.id, FaAnalysis.analysis_number).where(
            FaAnalysis.organisation_id == self.org)).all())
        return [{"id": str(o.id), "key": o.key, "status": o.status, "category": o.category, "direction": o.direction,
                 "severity": o.severity, "title": o.title, "detail": o.detail, "evidence": o.evidence,
                 "first_analysis": nums.get(o.first_analysis_id), "last_analysis": nums.get(o.last_analysis_id),
                 "resolved_analysis": nums.get(o.resolved_analysis_id), "occurrences": o.occurrences,
                 "history": o.history, "first_seen": o.created_at.isoformat(), "updated_at": o.updated_at.isoformat()}
                for o in rows]

    def status(self) -> dict:
        last_ok = self._last()
        last_any = self._last(None)
        sched = self.schedule()
        changed = data.latest_data_change(self.db, self.org)
        running = self.db.scalars(select(OperationRun).where(
            OperationRun.organisation_id == self.org, OperationRun.agent_code == AGENT, OperationRun.run_type == JOB,
            OperationRun.status.in_(("queued", "running"))).order_by(OperationRun.created_at.desc()).limit(1)).first()
        return {"last_successful": self.brief(last_ok) if last_ok else None,
                "last_check": self.brief(last_any) if last_any else None,
                "data_last_changed": changed.isoformat() if changed else None,
                "new_data_since_last_analysis": bool(changed and (last_ok is None or changed > last_ok.created_at)),
                "schedule": sched,
                "job": {"id": str(running.id), "status": running.status, "progress_message": running.progress_message}
                if running else None,
                "open_observations": self.db.scalar(select(func.count()).select_from(FaObservation).where(
                    FaObservation.organisation_id == self.org, FaObservation.status == "open")) or 0}

    # -- schedule -----------------------------------------------------------------------------------------------
    def _schedule_row(self) -> FaSchedule | None:
        return self.db.scalars(select(FaSchedule).where(FaSchedule.organisation_id == self.org)).first()

    def schedule(self) -> dict:
        s = self._schedule_row()
        tz = _tz(self.db, self.org)
        if s is None:
            return {"enabled": False, "frequency": "weekly", "time_of_day": "07:00", "weekday": 0, "day_of_month": 1,
                    "next_run_at": None, "last_queued_at": None, "run_as": None, "time_zone": str(tz)}
        run_as = self.db.get(User, s.run_as_user_id) if s.run_as_user_id else None
        return {"enabled": s.enabled, "frequency": s.frequency, "time_of_day": s.time_of_day, "weekday": s.weekday,
                "day_of_month": s.day_of_month, "next_run_at": s.next_run_at.isoformat() if s.next_run_at else None,
                "last_queued_at": s.last_queued_at.isoformat() if s.last_queued_at else None,
                "run_as": run_as.full_name if run_as else None, "time_zone": str(tz)}

    def save_schedule(self, *, enabled: bool, frequency: str, time_of_day: str, weekday: int = 0,
                      day_of_month: int = 1) -> dict:
        if frequency not in FREQUENCIES:
            raise ValidationFailed("Frequency must be daily, weekly or monthly")
        try:
            hh, mm = (int(x) for x in time_of_day.split(":"))
            if not (0 <= hh < 24 and 0 <= mm < 60) or len(time_of_day) != 5:
                raise ValueError
        except ValueError as exc:
            raise ValidationFailed("Time must be HH:MM (24-hour)") from exc
        if not 0 <= weekday <= 6:
            raise ValidationFailed("Weekday must be 0 (Monday) to 6 (Sunday)")
        if not 1 <= day_of_month <= 28:
            raise ValidationFailed("Day of the month must be 1 to 28 (so it exists in every month)")
        s = self._schedule_row()
        before = self.schedule()
        if s is None:
            s = FaSchedule(organisation_id=self.org)
            self.db.add(s)
        s.enabled, s.frequency, s.time_of_day, s.weekday, s.day_of_month = (enabled, frequency, time_of_day, weekday,
                                                                            day_of_month)
        s.run_as_user_id = s.updated_by = self.ctx.actor.user_id
        s.next_run_at = next_run(s, datetime.now(UTC), _tz(self.db, self.org)) if enabled else None
        self.db.flush()
        after = self.schedule()
        AuditService(self.db).record("financial_reporting.monitoring_schedule_saved", actor=self.ctx.actor,
                                     organisation_id=self.org, entity_type="fa_schedule", entity_id=s.id,
                                     details={"before": before, "after": after})
        self.db.commit()
        return after

    def queue(self, trigger: str = "manual", background_tasks=None) -> OperationRun:
        """Queue a monitoring analysis on the job runner (runs now unless JOB_MODE=worker)."""
        from app.platform import jobs

        run = jobs.enqueue(self.db, self.ctx, agent_code=AGENT, run_type=JOB, config={},
                           inputs={"trigger": trigger})
        self.db.commit()
        jobs.dispatch(run.id, background_tasks)
        return run

    def _names(self, ids) -> dict:
        ids = {i for i in ids if i}
        return dict(self.db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}


# --- job handler, scheduler hook and CLI -----------------------------------------------------------------------
def job_handler(db: Session, run: OperationRun, progress) -> dict:
    ctx = context_for(db, run.organisation_id, run.created_by)
    progress(10, "Checking for new accounting data")
    a = MonitoringService(db, ctx).analyse(trigger=(run.inputs or {}).get("trigger", "manual"),
                                           operation_run_id=run.id)
    return {"analysis_id": str(a.id), "analysis_number": a.analysis_number, "status": a.status, "message": a.message}


def _pending_job(db: Session, organisation_id: uuid.UUID) -> bool:
    return db.scalar(select(func.count()).select_from(OperationRun).where(
        OperationRun.organisation_id == organisation_id, OperationRun.agent_code == AGENT, OperationRun.run_type == JOB,
        OperationRun.status.in_(("queued", "running")))) > 0


def periodic(now: datetime) -> int:
    """Platform scheduler hook: queue due scheduled analyses and analyses of newly imported data."""
    from app.platform import jobs

    queued: list[uuid.UUID] = []
    with SessionLocal() as db:
        due = db.scalars(select(FaSchedule).where(FaSchedule.enabled.is_(True), FaSchedule.next_run_at <= now)
                         .with_for_update(skip_locked=True)).all()
        for s in due:
            try:
                if not AgentService(db).is_enabled(s.organisation_id, AGENT):
                    s.next_run_at = next_run(s, now, _tz(db, s.organisation_id))
                    continue
                ctx = context_for(db, s.organisation_id, s.run_as_user_id)
                if not _pending_job(db, s.organisation_id):
                    run = jobs.enqueue(db, ctx, agent_code=AGENT, run_type=JOB, config={},
                                       inputs={"trigger": "scheduled"})
                    queued.append(run.id)
                s.last_queued_at = now
            except ValidationFailed as exc:
                log.error("scheduled_analysis_not_queued", organisation=str(s.organisation_id), reason=exc.message)
            s.next_run_at = next_run(s, now, _tz(db, s.organisation_id))
        db.commit()
        queued += _new_data(db, now)
    for rid in queued:
        jobs.dispatch(rid)
    return len(queued)


def _new_data(db: Session, now: datetime) -> list[uuid.UUID]:
    """Organisations with data accepted after their last analysis, where automatic analysis is switched on."""
    from app.agents.financial_reporting.models import FrDataset
    from app.platform import jobs

    out = []
    orgs = db.scalars(select(FrDataset.organisation_id).distinct()).all()
    for org_id in orgs:
        if not AgentService(db).is_enabled(org_id, AGENT):
            continue
        st = data.analyst_settings(db, org_id)
        if not st.get("auto_analyse_on_import") or data.latest_run(db, org_id, unfiltered=False) is None:
            continue
        changed = data.latest_data_change(db, org_id)
        last = db.scalar(select(func.max(FaAnalysis.created_at)).where(FaAnalysis.organisation_id == org_id))
        if changed is None or (last is not None and last >= changed) or _pending_job(db, org_id):
            continue
        ds = db.scalars(select(FrDataset).where(FrDataset.organisation_id == org_id)
                        .order_by(FrDataset.created_at.desc()).limit(1)).first()
        try:
            ctx = context_for(db, org_id, ds.created_by if ds else None)
        except ValidationFailed:
            continue
        run = jobs.enqueue(db, ctx, agent_code=AGENT, run_type=JOB, config={}, inputs={"trigger": "new_data"})
        out.append(run.id)
    db.commit()
    return out


def run_for_organisation_code(db: Session, code: str, email: str | None = None) -> dict:
    org = db.scalars(select(Organisation).where(Organisation.code == code)).first()
    if org is None:
        raise ValidationFailed(f"Organisation {code} not found")
    if not AgentService(db).is_enabled(org.id, AGENT):
        raise ValidationFailed("Financial Reporting is not enabled for this organisation")
    if email:
        user = db.scalars(select(User).where(User.email == email)).first()
        uid = user.id if user else None
    else:
        s = db.scalars(select(FaSchedule).where(FaSchedule.organisation_id == org.id)).first()
        uid = s.run_as_user_id if s else None
        if uid is None:
            uid = db.scalar(select(UserOrganisation.user_id).join(Role, Role.id == UserOrganisation.role_id)
                            .where(UserOrganisation.organisation_id == org.id, Role.code == "administrator",
                                   UserOrganisation.is_active.is_(True)).limit(1))
    ctx = context_for(db, org.id, uid)
    a = MonitoringService(db, ctx).analyse(trigger="cli")
    lines = [f"{o['severity'].upper():6s} {o['title']}" for o in (a.results.get("observations") or [])[:15]]
    return {"message": f"Analysis {a.analysis_number} ({a.status}): {a.message}", "lines": lines}


def queue_after_import(db: Session, ctx: OrgContext, background_tasks=None) -> uuid.UUID | None:
    """Called after an actual dataset, register or portfolio is accepted: analyse it now when switched on."""
    st = data.analyst_settings(db, ctx.organisation_id)
    # Only once reporting is set up (a run exists): the first imports of a new organisation are not analysed.
    if not st.get("auto_analyse_on_import") or _pending_job(db, ctx.organisation_id) \
            or data.latest_run(db, ctx.organisation_id, unfiltered=False) is None:
        return None
    return MonitoringService(db, ctx).queue("new_data", background_tasks).id


__all__ = ["COMMENTARY_TASK", "JOB", "FaCommentary", "MonitoringService", "job_handler", "next_run", "periodic"]
