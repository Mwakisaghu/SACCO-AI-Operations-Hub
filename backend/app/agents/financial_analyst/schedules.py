"""Scheduled analyses (D-117).

A schedule runs a request once, daily, weekly or monthly at a chosen time in the organisation's time zone, on
the data chosen by its period rule. The platform scheduler calls `periodic(now)` every minute:

- due schedules are claimed with SELECT ... FOR UPDATE SKIP LOCKED, and each occurrence can be run only once
  (unique index on schedule, occurrence and attempt), so several scheduler processes never duplicate a run;
- if a previous run of the schedule is still queued or running, the occurrence is recorded as skipped;
- missed occurrences (the scheduler was stopped) are not replayed one by one: one catch-up run is made and the
  number missed is recorded;
- unchanged data (same fingerprint as the last successful run) is skipped or produces a short monitoring update,
  as the schedule says;
- when Claude cannot be reached (network, rate limit, provider error), the occurrence is retried after 15 and
  then 60 minutes; after that it is recorded as failed and the schedule carries on;
- every outcome is stored on the schedule (last run, status, message, consecutive failures) and in the history.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.financial_analyst import content as content_mod
from app.agents.financial_analyst.connection import AGENT
from app.agents.financial_analyst.data_provider import PERIOD_RULES
from app.agents.financial_analyst.models import AnalystRun, AnalystSchedule
from app.core.errors import NotFound, ValidationFailed
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.platform.models import Organisation, Role, User, UserOrganisation
from app.platform.services.agent_service import AgentService
from app.platform.services.audit_service import AuditService
from app.platform.services.context import Actor, OrgContext

log = get_logger("financial_analyst.scheduler")
FREQUENCIES = ("once", "daily", "weekly", "monthly")
ON_UNCHANGED = ("skip", "monitoring_update")
RETRY_DELAYS = (timedelta(minutes=15), timedelta(minutes=60))
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _tz(db: Session, organisation_id) -> ZoneInfo:
    org = db.get(Organisation, organisation_id)
    try:
        return ZoneInfo(org.time_zone) if org and org.time_zone else ZoneInfo("UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _last_day(y: int, m: int) -> int:
    return ((date(y + (m == 12), m % 12 + 1, 1)) - timedelta(days=1)).day


def next_run(s: AnalystSchedule, after: datetime, tz: ZoneInfo) -> datetime | None:
    """The first scheduled moment strictly after `after` (UTC), or None (a one-off already past)."""
    hh, mm = (int(x) for x in s.time_of_day.split(":"))
    if s.frequency == "once":
        d = date.fromisoformat(s.run_on)
        at = datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz).astimezone(UTC)
        return at if at > after else None
    local = after.astimezone(tz)
    for i in range(400):
        day = local.date() + timedelta(days=i)
        if s.frequency == "weekly" and day.weekday() != s.weekday:
            continue
        if s.frequency == "monthly":
            target = _last_day(day.year, day.month) if not s.day_of_month else s.day_of_month
            if day.day != target:
                continue
        cand = datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
        if cand > local:
            return cand.astimezone(UTC)
    raise ValidationFailed("Could not work out the next scheduled time")


def describe(s: AnalystSchedule) -> str:
    at = f"at {s.time_of_day}"
    if s.frequency == "once":
        return f"Once on {s.run_on} {at}"
    if s.frequency == "daily":
        return f"Every day {at}"
    if s.frequency == "weekly":
        return f"Every {WEEKDAYS[s.weekday or 0]} {at}"
    return f"Monthly on the {'last day' if not s.day_of_month else _ordinal(s.day_of_month)} {at}"


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def context_for(db: Session, organisation_id: uuid.UUID, user_id: uuid.UUID | None) -> OrgContext:
    """The context a background run works in: the member who requested it or owns the schedule."""
    if user_id is None:
        raise ValidationFailed("No member to run the analysis as. Save the schedule again.")
    row = db.execute(select(User, Role).join(UserOrganisation, UserOrganisation.user_id == User.id)
                     .join(Role, Role.id == UserOrganisation.role_id)
                     .where(User.id == user_id, UserOrganisation.organisation_id == organisation_id,
                            UserOrganisation.is_active.is_(True), User.is_active.is_(True))).first()
    if row is None:
        raise ValidationFailed("The member this analysis runs as is no longer active in the organisation. Save the "
                               "schedule again as an active member.")
    user, role = row
    perms = frozenset(p.code for p in role.permissions)
    from app.agents.financial_analyst.permissions import P

    if P.RUN not in perms:
        raise ValidationFailed("The member this analysis runs as may no longer run the Financial Analyst.")
    return OrgContext(Actor(user.id, user.email, None), organisation_id, role.code, perms)


class ScheduleService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    @property
    def org(self) -> uuid.UUID:
        return self.ctx.organisation_id

    def _get(self, schedule_id: uuid.UUID) -> AnalystSchedule:
        s = self.db.scalars(select(AnalystSchedule).where(AnalystSchedule.id == schedule_id,
                                                          AnalystSchedule.organisation_id == self.org)).first()
        if s is None:
            raise NotFound("Schedule not found")
        return s

    def out(self, s: AnalystSchedule) -> dict:
        names = dict(self.db.execute(select(User.id, User.full_name).where(
            User.id.in_([i for i in (s.run_as_user_id, s.created_by) if i]))).all())
        return {"id": str(s.id), "name": s.name, "request": s.request, "quick_action": s.quick_action,
                "parameters": s.parameters, "frequency": s.frequency, "time_of_day": s.time_of_day,
                "weekday": s.weekday, "day_of_month": s.day_of_month, "run_on": s.run_on,
                "period_rule": s.period_rule, "period_rule_label": PERIOD_RULES.get(s.period_rule),
                "on_unchanged": s.on_unchanged, "enabled": s.enabled, "description": describe(s),
                "time_zone": str(_tz(self.db, self.org)),
                "next_run_at": s.next_run_at.isoformat() if s.next_run_at else None,
                "retry_at": s.retry_at.isoformat() if s.retry_at else None,
                "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
                "last_status": s.last_status, "last_message": s.last_message,
                "last_run_id": str(s.last_run_id) if s.last_run_id else None,
                "consecutive_failures": s.consecutive_failures, "run_as": names.get(s.run_as_user_id),
                "created_by": names.get(s.created_by), "created_at": s.created_at.isoformat(),
                "runs": self.db.scalar(select(func.count()).select_from(AnalystRun)
                                       .where(AnalystRun.schedule_id == s.id))}

    def list(self) -> list[dict]:
        rows = self.db.scalars(select(AnalystSchedule).where(AnalystSchedule.organisation_id == self.org)
                               .order_by(AnalystSchedule.created_at)).all()
        return [self.out(s) for s in rows]

    def _apply(self, s: AnalystSchedule, body: dict) -> None:
        from app.agents.financial_analyst.service import clean_parameters

        name = (body.get("name") or "").strip()
        request = (body.get("request") or "").strip()
        qa = body.get("quick_action") or None
        if qa and qa not in content_mod.QUICK_ACTIONS:
            raise ValidationFailed("Unknown quick action")
        if not request and qa:
            request = content_mod.QUICK_ACTIONS[qa]
        if not name or len(name) > 150:
            raise ValidationFailed("Give the schedule a name (up to 150 characters)")
        if not request or len(request) > 4000:
            raise ValidationFailed("Type the request the schedule should run (up to 4,000 characters)")
        freq = body.get("frequency")
        if freq not in FREQUENCIES:
            raise ValidationFailed("Frequency must be once, daily, weekly or monthly")
        tod = str(body.get("time_of_day") or "")
        try:
            hh, mm = (int(x) for x in tod.split(":"))
            if len(tod) != 5 or not (0 <= hh < 24 and 0 <= mm < 60):
                raise ValueError
        except ValueError as exc:
            raise ValidationFailed("Time must be HH:MM (24-hour)") from exc
        weekday = day = run_on = None
        if freq == "weekly":
            weekday = body.get("weekday")
            if not isinstance(weekday, int) or not 0 <= weekday <= 6:
                raise ValidationFailed("Choose a weekday (0 = Monday … 6 = Sunday)")
        if freq == "monthly":
            day = body.get("day_of_month")
            if not isinstance(day, int) or not 0 <= day <= 28:
                raise ValidationFailed("Day of the month must be 1 to 28, or 0 for the last day")
        if freq == "once":
            try:
                run_on = date.fromisoformat(str(body.get("run_on") or "")).isoformat()
            except ValueError as exc:
                raise ValidationFailed("Choose the date for a one-off run (YYYY-MM-DD)") from exc
        rule = body.get("period_rule") or "latest"
        if rule not in PERIOD_RULES or rule == "dataset":
            raise ValidationFailed("Choose a period rule (a schedule follows the data, so not a fixed dataset)")
        on_unchanged = body.get("on_unchanged") or "skip"
        if on_unchanged not in ON_UNCHANGED:
            raise ValidationFailed("When the data is unchanged: skip or monitoring_update")
        params = clean_parameters({**(body.get("parameters") or {}), "period_rule": rule})
        params.pop("dataset_id", None)
        s.name, s.request, s.quick_action, s.parameters = name, request, qa, params
        s.frequency, s.time_of_day, s.weekday, s.day_of_month, s.run_on = freq, tod, weekday, day, run_on
        s.period_rule, s.on_unchanged = rule, on_unchanged
        s.enabled = bool(body.get("enabled", True))
        s.run_as_user_id = s.updated_by = self.ctx.actor.user_id
        s.retry_at = s.retry_of = None
        s.retries = 0
        s.next_run_at = next_run(s, datetime.now(UTC), _tz(self.db, self.org)) if s.enabled else None
        if s.enabled and s.next_run_at is None:
            raise ValidationFailed("The date and time of this one-off run have already passed")

    def create(self, body: dict) -> dict:
        s = AnalystSchedule(organisation_id=self.org, created_by=self.ctx.actor.user_id)
        self._apply(s, body)
        self.db.add(s)
        self.db.flush()
        self._audit("financial_analyst.schedule_created", s, {"after": self._audit_view(s)})
        self.db.commit()
        return self.out(s)

    def update(self, schedule_id: uuid.UUID, body: dict) -> dict:
        s = self._get(schedule_id)
        before = self._audit_view(s)
        self._apply(s, body)
        self._audit("financial_analyst.schedule_changed", s, {"before": before, "after": self._audit_view(s)})
        self.db.commit()
        return self.out(s)

    def set_enabled(self, schedule_id: uuid.UUID, enabled: bool) -> dict:
        s = self._get(schedule_id)
        s.enabled = enabled
        s.retry_at = s.retry_of = None
        s.retries = 0
        s.updated_by = s.run_as_user_id = self.ctx.actor.user_id
        s.next_run_at = next_run(s, datetime.now(UTC), _tz(self.db, self.org)) if enabled else None
        if enabled and s.next_run_at is None:
            raise ValidationFailed("This one-off run's date has passed. Change the date to enable it.")
        self._audit("financial_analyst.schedule_enabled" if enabled else "financial_analyst.schedule_disabled", s, {})
        self.db.commit()
        return self.out(s)

    def delete(self, schedule_id: uuid.UUID) -> None:
        s = self._get(schedule_id)
        self._audit("financial_analyst.schedule_deleted", s, {"before": self._audit_view(s)})
        self.db.delete(s)  # runs keep their history (schedule_id is set to NULL)
        self.db.commit()

    def run_now(self, schedule_id: uuid.UUID, background_tasks=None) -> AnalystRun:
        from app.agents.financial_analyst.service import AnalystService

        s = self._get(schedule_id)
        if _pending(self.db, s.id):
            raise ValidationFailed("This schedule already has an analysis queued or running.")
        return AnalystService(self.db, self.ctx).submit(background_tasks, request=s.request, quick_action=s.quick_action,
                                                        parameters=s.parameters, trigger="manual", schedule=s,
                                                        scheduled_for=datetime.now(UTC))

    def _audit_view(self, s: AnalystSchedule) -> dict:
        return {"name": s.name, "frequency": s.frequency, "time_of_day": s.time_of_day, "weekday": s.weekday,
                "day_of_month": s.day_of_month, "run_on": s.run_on, "period_rule": s.period_rule,
                "on_unchanged": s.on_unchanged, "enabled": s.enabled, "request": s.request[:300]}

    def _audit(self, action: str, s: AnalystSchedule, details: dict) -> None:
        AuditService(self.db).record(action, actor=self.ctx.actor, organisation_id=self.org,
                                     entity_type="analyst_schedule", entity_id=s.id, details=details)


def _pending(db: Session, schedule_id: uuid.UUID) -> bool:
    return bool(db.scalar(select(func.count()).select_from(AnalystRun).where(
        AnalystRun.schedule_id == schedule_id, AnalystRun.status.in_(("queued", "running")))))


def _missed(s: AnalystSchedule, now: datetime, tz: ZoneInfo) -> int:
    """Occurrences between the due time and now, beyond the one being run."""
    if s.frequency == "once" or s.next_run_at is None:
        return 0
    n, t = 0, s.next_run_at
    while n < 1000:
        t = next_run(s, t, tz)
        if t is None or t > now:
            return n
        n += 1
    return n


def periodic(now: datetime) -> int:
    """Platform scheduler hook: start due scheduled analyses and retries."""
    from app.agents.financial_analyst.service import AnalystService
    from app.platform import jobs

    queued: list[uuid.UUID] = []
    with SessionLocal() as db:
        due = db.scalars(select(AnalystSchedule).where(
            AnalystSchedule.enabled.is_(True),
            ((AnalystSchedule.next_run_at <= now) | (AnalystSchedule.retry_at <= now)))
            .order_by(AnalystSchedule.next_run_at).with_for_update(skip_locked=True)).all()
        for s in due:
            tz = _tz(db, s.organisation_id)
            # A regular occurrence that is due wins over a pending retry (it uses newer data).
            is_retry = (s.retry_at is not None and s.retry_at <= now
                        and not (s.next_run_at is not None and s.next_run_at <= now))
            occurrence = s.retry_of if is_retry else s.next_run_at
            attempt = s.retries + 1 if is_retry else 1
            missed = 0 if is_retry else _missed(s, now, tz)
            if is_retry:
                s.retry_at = None
            else:
                s.next_run_at = next_run(s, now, tz)
                if s.next_run_at is None:  # one-off: done
                    s.enabled = False
                s.retry_at = s.retry_of = None
                s.retries = 0
            try:
                if not AgentService(db).is_enabled(s.organisation_id, AGENT):
                    _record(s, now, "skipped", "The Financial Analyst is not enabled for this organisation.")
                    continue
                if _pending(db, s.id):
                    _record(s, now, "skipped", "The previous analysis of this schedule was still running; this "
                                               "occurrence was skipped.")
                    continue
                ctx = context_for(db, s.organisation_id, s.run_as_user_id)
                with db.begin_nested():
                    run = AnalystService(db, ctx).create(
                        request=s.request, quick_action=s.quick_action, parameters=s.parameters, trigger="scheduled",
                        schedule=s, scheduled_for=occurrence, attempt=attempt, check_available=False)
                    if missed:
                        run.message = f"Catch-up run: {missed} earlier occurrence(s) were missed while the scheduler " \
                                      "was not running."
                s.last_run_at, s.last_status, s.last_run_id = now, "queued", run.id
                s.last_message = run.message
                queued.append(run.operation_run_id)
            except IntegrityError:
                log.info("scheduled_occurrence_already_run", schedule=str(s.id))
            except ValidationFailed as exc:
                _record(s, now, "failed", exc.message)
                s.consecutive_failures += 1
                log.error("scheduled_analysis_not_started", schedule=str(s.id), reason=exc.message)
        db.commit()
    for op_id in queued:
        jobs.dispatch(op_id)
    return len(queued)


def _record(s: AnalystSchedule, now: datetime, status: str, message: str) -> None:
    s.last_run_at, s.last_status, s.last_message = now, status, message


def after_run(db: Session, run: AnalystRun, *, retryable: bool) -> None:
    """Update the run's schedule with the outcome (called by the job handler, in its transaction)."""
    if not run.schedule_id:
        return
    s = db.get(AnalystSchedule, run.schedule_id)
    if s is None:
        return
    s.last_run_at, s.last_status, s.last_message, s.last_run_id = run.finished_at, run.status, run.message, run.id
    if run.status in ("completed", "completed_with_issues"):
        s.consecutive_failures, s.retries = 0, 0
        s.retry_at = s.retry_of = None
        if run.data_fingerprint:
            s.last_fingerprint = run.data_fingerprint
    elif run.status == "failed":
        s.consecutive_failures += 1
        if retryable and run.trigger == "scheduled" and run.attempt <= len(RETRY_DELAYS):
            s.retries = run.attempt
            s.retry_of = run.scheduled_for
            s.retry_at = datetime.now(UTC) + RETRY_DELAYS[run.attempt - 1]
            s.last_message = f"{run.message} A retry is scheduled."
            if s.frequency == "once":
                s.enabled = True  # keep a one-off schedule alive for its retries
    if s.frequency == "once" and s.retry_at is None and s.next_run_at is None:
        s.enabled = False
