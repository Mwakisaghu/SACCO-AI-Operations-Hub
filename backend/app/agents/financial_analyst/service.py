"""Analyses: create, execute (job handler), list, view, compare and re-run.

Execution stages are real steps, recorded on the run as they happen (and mirrored on the operation run's
progress): preparing the request, retrieving the data, loading the instructions and skills, Claude's analysis
(each data tool call is reported), checking, revising (only when the checks found errors) and saving.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.orm import Session

from app.agents.financial_analyst import content as content_mod
from app.agents.financial_analyst.connection import AGENT, Connection
from app.agents.financial_analyst.data_provider import PERIOD_RULES, FinancialDataProvider, NoData, today_in
from app.agents.financial_analyst.instructions import load_for
from app.agents.financial_analyst.models import FINISHED, AnalystRun, AnalystSchedule
from app.agents.financial_analyst.runner import AnalysisFailed, ClaudeAnalyst
from app.agents.financial_analyst.schema import OUTPUT_CONTRACT
from app.core.config import get_settings
from app.core.errors import NotFound, ServiceUnavailable, ValidationFailed
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.platform.ai.provider import AIUnavailable
from app.platform.models import AIAnalysis, OperationRun, Organisation, User
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext
from app.platform.services.settings_service import SettingsService

log = get_logger("financial_analyst")
JOB = "analysis"
FY_SETTING = f"{AGENT}.fiscal_year_start_month"
MAX_REQUEST = 4000
STAGES = (
    ("prepare", "Preparing the request"),
    ("data", "Retrieving financial data"),
    ("skills", "Loading instructions and skills"),
    ("analyse", "Claude is analysing"),
    ("check", "Checking the results"),
    ("revise", "Revising after the checks"),
    ("save", "Saving the results"),
)
_PCT = {"prepare": 5, "data": 15, "skills": 25, "analyse": 40, "check": 85, "revise": 88, "save": 96}
MONITORING_REQUEST = (
    "Monitoring update. The data has not changed since the previous scheduled analysis (summary below). Confirm "
    "the position briefly: restate the key figures, note anything that now needs attention given the time that has "
    "passed (for example upcoming liquidity needs or overdue actions from the previous recommendations), and keep "
    "the result short.")


def _now() -> datetime:
    return datetime.now(UTC)


def clean_parameters(p: dict | None) -> dict:
    p = dict(p or {})
    out: dict = {}
    rule = p.get("period_rule") or ("dataset" if p.get("dataset_id") else "latest")
    if rule not in PERIOD_RULES:
        raise ValidationFailed("Unknown period rule")
    out["period_rule"] = rule
    if p.get("dataset_id"):
        try:
            out["dataset_id"] = str(uuid.UUID(str(p["dataset_id"])))
        except ValueError as exc:
            raise ValidationFailed("dataset_id must be an id") from exc
    if p.get("horizon_months") is not None:
        h = int(p["horizon_months"])
        if h not in (3, 6, 12, 18, 24, 36):
            raise ValidationFailed("The horizon must be 3, 6, 12, 18, 24 or 36 months")
        out["horizon_months"] = h
    if p.get("frequency"):
        if p["frequency"] not in ("monthly", "quarterly", "annual"):
            raise ValidationFailed("Frequency must be monthly, quarterly or annual")
        out["frequency"] = p["frequency"]
    if p.get("scenarios"):
        sc = [str(x).strip()[:60] for x in p["scenarios"] if str(x).strip()][:6]
        out["scenarios"] = sc
    if p.get("upload_ids"):
        try:
            out["upload_ids"] = [str(uuid.UUID(str(u))) for u in p["upload_ids"]][:10]
        except ValueError as exc:
            raise ValidationFailed("upload_ids must be ids") from exc
    if p.get("skills"):
        out["skills"] = [str(s)[:60] for s in p["skills"]][:7]
    if p.get("assumptions"):
        rows = []
        for a in p["assumptions"][:80]:
            if not isinstance(a, dict) or not str(a.get("key") or a.get("name") or "").strip():
                raise ValidationFailed("Each assumption needs a key")
            v = a.get("value")
            if isinstance(v, str):
                v = v[:200]
            elif v is not None and not isinstance(v, int | float):
                raise ValidationFailed("Assumption values must be numbers or short text")
            rows.append({"key": str(a.get("key") or a.get("name"))[:60], "name": str(a.get("name") or "")[:150],
                         "value": v, "unit": str(a.get("unit") or "")[:30],
                         "scenario": str(a.get("scenario") or "base")[:60]})
        out["assumptions"] = rows
    return out


def _title(request: str, quick_action: str | None) -> str:
    if quick_action and quick_action in content_mod.QUICK_ACTIONS:
        return content_mod.QUICK_ACTIONS[quick_action]
    t = " ".join(request.split())
    return (t[:117] + "…") if len(t) > 120 else t


class AnalystService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    @property
    def org(self) -> uuid.UUID:
        return self.ctx.organisation_id

    # -- create -------------------------------------------------------------------------------------------------
    def _next_number(self) -> int:
        self.db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"analyst_runs:{self.org}"})
        return int(self.db.scalar(select(func.coalesce(func.max(AnalystRun.run_number), 0))
                                  .where(AnalystRun.organisation_id == self.org)) or 0) + 1

    def create(self, *, request: str, quick_action: str | None = None, parameters: dict | None = None,
               trigger: str = "manual", schedule: AnalystSchedule | None = None, scheduled_for: datetime | None = None,
               attempt: int = 1, parent: AnalystRun | None = None, check_available: bool = True) -> AnalystRun:
        request = (request or "").strip()
        if quick_action and quick_action not in content_mod.QUICK_ACTIONS:
            raise ValidationFailed("Unknown quick action")
        if not request and quick_action:
            request = content_mod.QUICK_ACTIONS[quick_action]
        if not request:
            raise ValidationFailed("Type what you would like the analyst to do, or choose a quick action.")
        if len(request) > MAX_REQUEST:
            raise ValidationFailed(f"Requests are limited to {MAX_REQUEST:,} characters.")
        params = clean_parameters(parameters)
        if params.get("skills"):
            content_mod.select_skills(load_for(self.db, self.org), request, None, params["skills"])  # validates names
        if check_available:
            ok, reason = Connection(self.db, self.ctx).availability()
            if not ok:
                raise ServiceUnavailable(reason)
        run = AnalystRun(organisation_id=self.org, run_number=self._next_number(), title=_title(request, quick_action),
                         request=request, quick_action=quick_action, parameters=params, trigger=trigger,
                         schedule_id=schedule.id if schedule else None, scheduled_for=scheduled_for, attempt=attempt,
                         parent_run_id=parent.id if parent else None, status="queued",
                         stages=[{"key": k, "label": label, "status": "pending"} for k, label in STAGES],
                         created_by=self.ctx.actor.user_id)
        self.db.add(run)
        self.db.flush()
        from app.platform import jobs

        op = jobs.enqueue(self.db, self.ctx, agent_code=AGENT, run_type=JOB, config={},
                          inputs={"analyst_run_id": str(run.id)})
        run.operation_run_id = op.id
        AuditService(self.db).record("financial_analyst.run_requested", actor=self.ctx.actor, organisation_id=self.org,
                                     entity_type="analyst_run", entity_id=run.id,
                                     details={"run_number": run.run_number, "trigger": trigger,
                                              "quick_action": quick_action, "parameters": params})
        self.db.flush()
        return run

    def submit(self, background_tasks=None, **kw) -> AnalystRun:
        run = self.create(**kw)
        self.db.commit()
        from app.platform import jobs

        jobs.dispatch(run.operation_run_id, background_tasks)
        self.db.expire_all()
        return self._get(run.id)

    def rerun(self, run_id: uuid.UUID, *, assumptions: list[dict] | None = None, request: str | None = None,
              parameters: dict | None = None, background_tasks=None) -> AnalystRun:
        parent = self._get(run_id)
        params = {**(parent.parameters or {}), **(parameters or {})}
        if assumptions is not None:
            params["assumptions"] = assumptions
        return self.submit(background_tasks, request=(request or parent.request), quick_action=parent.quick_action,
                           parameters=params, trigger="rerun", parent=parent)

    # -- read ---------------------------------------------------------------------------------------------------
    def _get(self, run_id: uuid.UUID) -> AnalystRun:
        r = self.db.scalars(select(AnalystRun).where(AnalystRun.id == run_id,
                                                     AnalystRun.organisation_id == self.org)).first()
        if r is None:
            raise NotFound("Analysis not found")
        return r

    def _names(self, ids) -> dict:
        ids = {i for i in ids if i}
        return dict(self.db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}

    def summary(self, r: AnalystRun, names: dict | None = None) -> dict:
        names = names if names is not None else self._names([r.created_by])
        res = r.result or {}
        errors = sum(1 for c in r.checks or [] if c.get("severity") == "error")
        current = next((s for s in r.stages or [] if s.get("status") == "running"), None)
        return {"id": str(r.id), "run_number": r.run_number, "title": r.title, "request": r.request,
                "quick_action": r.quick_action, "trigger": r.trigger, "status": r.status, "message": r.message,
                "schedule_id": str(r.schedule_id) if r.schedule_id else None,
                "parent_run_id": str(r.parent_run_id) if r.parent_run_id else None,
                "period": res.get("period") or ((r.data_used or {}).get("current") or {}).get("label"),
                "skills": [s.get("title") or s.get("name") for s in r.skills or []],
                "check_errors": errors, "revised": r.revised, "model": r.model,
                "tokens": (r.input_tokens or 0) + (r.output_tokens or 0),
                "has_model": bool((res.get("model") or {}).get("periods")),
                "current_stage": current.get("label") if current else None,
                "created_by": names.get(r.created_by), "created_at": r.created_at.isoformat(),
                "finished_at": r.finished_at.isoformat() if r.finished_at else None, "duration_ms": r.duration_ms}

    def list(self, *, status: str | None = None, trigger: str | None = None, search: str | None = None,
             schedule_id: uuid.UUID | None = None, limit: int = 100, offset: int = 0) -> dict:
        q = select(AnalystRun).where(AnalystRun.organisation_id == self.org)
        if status:
            q = q.where(AnalystRun.status == status)
        if trigger:
            q = q.where(AnalystRun.trigger == trigger)
        if schedule_id:
            q = q.where(AnalystRun.schedule_id == schedule_id)
        if search:
            like = f"%{search.strip()[:100]}%"
            q = q.where(or_(AnalystRun.title.ilike(like), AnalystRun.request.ilike(like)))
        total = self.db.scalar(select(func.count()).select_from(q.subquery()))
        rows = list(self.db.scalars(q.order_by(AnalystRun.run_number.desc()).limit(limit).offset(offset)))
        names = self._names([r.created_by for r in rows])
        return {"items": [self.summary(r, names) for r in rows], "total": total}

    def detail(self, run_id: uuid.UUID) -> dict:
        r = self._get(run_id)
        out = self.summary(r)
        out.update({"parameters": r.parameters, "stages": r.stages, "skills_used": r.skills,
                    "instructions_sha256": r.instructions_sha256, "data_used": r.data_used,
                    "data_fingerprint": r.data_fingerprint, "tool_calls": r.tool_calls, "result": r.result,
                    "checks": r.checks, "error": r.error, "input_tokens": r.input_tokens,
                    "output_tokens": r.output_tokens, "started_at": r.started_at.isoformat() if r.started_at else None})
        return out

    def progress(self, run_id: uuid.UUID) -> dict:
        r = self._get(run_id)
        op = self.db.get(OperationRun, r.operation_run_id) if r.operation_run_id else None
        return {"id": str(r.id), "status": r.status, "stages": r.stages, "message": r.message,
                "progress": op.progress if op else None, "progress_message": op.progress_message if op else None}

    def last(self) -> dict | None:
        r = self.db.scalars(select(AnalystRun).where(AnalystRun.organisation_id == self.org,
                                                     AnalystRun.status.in_(("completed", "completed_with_issues")))
                            .order_by(AnalystRun.run_number.desc()).limit(1)).first()
        return self.summary(r) if r else None

    def compare(self, a: uuid.UUID, b: uuid.UUID) -> dict:
        ra, rb = self._get(a), self._get(b)

        def index(run, key, name="name"):
            return {str(x.get(name)).strip().lower(): x for x in ((run.result or {}).get(key) or [])}

        def rows(key, name="name"):
            ia, ib = index(ra, key, name), index(rb, key, name)
            keys = list(dict.fromkeys(list(ia) + list(ib)))
            out = []
            for k in keys:
                xa, xb = ia.get(k), ib.get(k)
                va, vb = (xa or {}).get("value"), (xb or {}).get("value")
                out.append({"name": (xa or xb).get(name), "unit": (xa or xb).get("unit"), "a": va, "b": vb,
                            "change": (vb - va) if isinstance(va, int | float) and isinstance(vb, int | float)
                            else None})
            return out

        return {"a": self.summary(ra), "b": self.summary(rb), "key_metrics": rows("key_metrics"),
                "ratios": rows("ratios"),
                "risks": {"a": [x.get("title") for x in (ra.result or {}).get("risks") or []],
                          "b": [x.get("title") for x in (rb.result or {}).get("risks") or []]},
                "same_data": ra.data_fingerprint == rb.data_fingerprint and ra.data_fingerprint is not None}


# --- execution ----------------------------------------------------------------------------------------------------
class _Stages:
    """Records stage changes on the run (own session, committed at once, so the UI sees them live)."""

    def __init__(self, run_id: uuid.UUID, stages: list, progress):
        self.run_id, self.stages, self._progress = run_id, [dict(s) for s in stages], progress
        self.current: str | None = None

    def _write(self, message: str | None = None) -> None:
        with SessionLocal() as s:
            s.execute(update(AnalystRun).where(AnalystRun.id == self.run_id, AnalystRun.status == "running")
                      .values(stages=self.stages, **({"message": message} if message else {})))
            s.commit()

    def _set(self, key: str, **values) -> None:
        for st in self.stages:
            if st["key"] == key:
                st.update(values)

    def start(self, key: str, detail: str | None = None) -> None:
        if self.current and self.current != key:
            self.done(self.current)
        self.current = key
        self._set(key, status="running", started_at=_now().isoformat(), **({"detail": detail} if detail else {}))
        self._write()
        label = next(label for k, label in STAGES if k == key)
        self._progress(_PCT[key], f"{label}{': ' + detail if detail else ''}")

    def event(self, key: str, detail: str) -> None:
        if key != self.current:
            self.start(key, detail)
            return
        self._set(key, detail=detail)
        self._write()
        label = next(label for k, label in STAGES if k == key)
        self._progress(_PCT[key] + (5 if key == "analyse" else 0), f"{label}: {detail}")

    def done(self, key: str, detail: str | None = None) -> None:
        self._set(key, status="done", finished_at=_now().isoformat(), **({"detail": detail} if detail else {}))
        if self.current == key:
            self.current = None
        self._write()

    def finish(self, failed: bool = False) -> list:
        for st in self.stages:
            if st["status"] == "running":
                st["status"] = "failed" if failed else "done"
                st["finished_at"] = _now().isoformat()
            elif st["status"] == "pending":
                st["status"] = "skipped"
        return self.stages


def _organisation(db: Session, org_id: uuid.UUID) -> dict:
    o = db.get(Organisation, org_id)
    return {"name": o.name, "currency": o.base_currency, "time_zone": o.time_zone} if o else {}


def _previous_scheduled(db: Session, run: AnalystRun) -> AnalystRun | None:
    if not run.schedule_id:
        return None
    return db.scalars(select(AnalystRun).where(
        AnalystRun.schedule_id == run.schedule_id, AnalystRun.id != run.id,
        AnalystRun.status.in_(("completed", "completed_with_issues"))).order_by(AnalystRun.run_number.desc())
        .limit(1)).first()


def user_message(run: AnalystRun, facts: dict, skills: list, reason: str, required: set[str],
                 previous: AnalystRun | None = None, monitoring: bool = False) -> str:
    p = run.parameters or {}
    lines = [f"REQUEST:\n{MONITORING_REQUEST if monitoring else run.request}", ""]
    if monitoring:
        lines += [f"ORIGINAL SCHEDULED REQUEST: {run.request}", ""]
    opts = {k: p[k] for k in ("horizon_months", "frequency", "scenarios") if p.get(k)}
    if opts:
        lines += ["OPTIONS: " + json.dumps(opts), ""]
    if p.get("assumptions"):
        lines += [("USER-EDITED ASSUMPTIONS (use these values exactly and rebuild everything that depends on them; "
                   "report them in `assumptions` with basis 'management input'):"),
                  json.dumps(p["assumptions"], ensure_ascii=False), ""]
    if previous is not None and previous.result:
        pr = previous.result
        lines += [f"PREVIOUS RESULT (analysis #{previous.run_number}, {previous.created_at.date().isoformat()}):",
                  json.dumps({"executive_summary": pr.get("executive_summary"),
                              "key_metrics": [{k: m.get(k) for k in ("name", "value", "unit")}
                                              for m in (pr.get("key_metrics") or [])[:15]],
                              "recommendations": [r.get("title") for r in (pr.get("recommendations") or [])[:10]]},
                             ensure_ascii=False), ""]
    lines += [f"SKILLS LOADED: {', '.join(s.title for s in skills)} ({reason}).",
              f"REQUIRED RESULT PARTS: {', '.join(sorted(required)) or 'none beyond the summary'}.",
              f"RUN DATE: {datetime.now(UTC).date().isoformat()}", "",
              ("FACTS (JSON; balances debit-positive; trial balance rows are [account_no, opening, debit, credit, "
               "closing]; null means not supplied):"),
              json.dumps(facts, ensure_ascii=False, separators=(",", ":"), default=str)]
    return "\n".join(lines)


def execute_run(db: Session, op: OperationRun, progress) -> dict:
    """Job handler for run type `analysis`."""
    from app.agents.financial_analyst.schedules import after_run, context_for

    run_id = uuid.UUID((op.inputs or {})["analyst_run_id"])
    run = db.get(AnalystRun, run_id)
    if run is None or run.status in FINISHED:
        return {"skipped": True}
    try:
        ctx = context_for(db, run.organisation_id, run.created_by)
    except ValidationFailed as exc:
        run.status, run.message, run.error, run.finished_at = "failed", exc.message, exc.message, _now()
        run.stages = [{**st, "status": "skipped"} for st in run.stages or []]
        after_run(db, run, retryable=False)
        db.commit()
        return {"analyst_run_id": str(run.id), "status": "failed", "message": exc.message}
    run.status, run.started_at = "running", _now()
    db.commit()
    stages = _Stages(run.id, run.stages, progress)
    t0 = time.monotonic()
    outcome = None
    usage = (0, 0)
    calls: list = []
    status, message, error = "failed", None, None
    retryable = False
    try:
        stages.start("prepare")
        org = _organisation(db, run.organisation_id)
        fy_month = int(SettingsService(db).value(run.organisation_id, FY_SETTING) or 1)
        params = run.parameters or {}
        schedule = db.get(AnalystSchedule, run.schedule_id) if run.schedule_id else None
        stages.done("prepare", f"{'Scheduled' if schedule else 'Requested'} analysis #{run.run_number}")

        stages.start("data")
        provider_data = FinancialDataProvider(run.organisation_id)
        content = load_for(db, run.organisation_id)
        skills, reason = content_mod.select_skills(content, run.request, run.quick_action, params.get("skills"))
        required_data = {d for s in skills for d in s.required_data}
        required_outputs = {o for s in skills for o in s.outputs}
        sel = provider_data.resolve(period_rule=params.get("period_rule", "latest"),
                                    dataset_id=params.get("dataset_id"), today=today_in(org.get("time_zone")),
                                    fy_month=fy_month, upload_ids=params.get("upload_ids"))
        fp = sel.fingerprint()
        facts = provider_data.facts(sel, organisation={**org, "financial_year_start_month": fy_month},
                                    required=required_data)
        _store(run.id, data_used=sel.data_used(), data_fingerprint=fp)
        cur = sel.current
        stages.done("data", (f"{cur['label']}" if cur else "Uploaded files") +
                    (f"; missing: {', '.join(facts['data_missing'])}" if facts["data_missing"] else ""))

        monitoring = False
        previous = None
        if schedule is not None and run.trigger == "scheduled" and schedule.last_fingerprint == fp:
            previous = _previous_scheduled(db, run)
            if schedule.on_unchanged == "skip" or previous is None:
                status = "skipped"
                message = ("No new data since the previous scheduled analysis"
                           + (f" (#{previous.run_number})" if previous else "") + "; nothing to analyse.")
                raise _Skip()
            monitoring = True

        stages.start("skills", ", ".join(s.title for s in skills))
        system = content_mod.system_prompt(content, skills, OUTPUT_CONTRACT)
        _store(run.id, skills=[{"name": s.name, "title": s.title, "sha256": s.sha256,
                                "source": content.sources.get(content.skill_key(s.name), "builtin"),
                                "version": content.versions.get(content.skill_key(s.name))} for s in skills],
               instructions_sha256=content.instructions_sha256, facts=facts,
               data_used={**sel.data_used(), "instructions": {
                   "source": content.sources.get(content_mod.INSTRUCTIONS_KEY, "builtin"),
                   "version": content.versions.get(content_mod.INSTRUCTIONS_KEY)}},
               **({"title": f"Monitoring update: {run.title}"[:200]} if monitoring else {}))
        custom = [k for k in content.versions]
        stages.done("skills", f"{len(skills)} skill(s): {reason}" + (" (organisation edits in use)" if custom else ""))

        conn = Connection(db, ctx)
        ok, why = conn.availability()
        if not ok:
            raise AIUnavailable(why)
        provider = conn.provider()
        s = get_settings()
        stages.start("analyse", f"Sending the request to {getattr(provider, 'model', None) or 'Claude'}")
        agent = ClaudeAnalyst(provider, provider_data, max_tool_calls=s.financial_analyst_max_tool_calls,
                              max_tokens=s.financial_analyst_max_output_tokens, on_event=stages.event)
        outcome = agent.run(system=system, user_message=user_message(run, facts, skills, reason, required_outputs,
                                                                     previous, monitoring),
                            facts=facts, required_outputs=required_outputs)
        usage, calls = (outcome.input_tokens, outcome.output_tokens), outcome.tool_calls
        errors = [c for c in outcome.checks if c["severity"] == "error"]
        stages.done("check", f"{len(outcome.checks)} finding(s), {len(errors)} error(s)" if outcome.checks
                    else "All checks passed")
        if outcome.revised:
            stages.done("revise")
        stages.start("save")
        status = "completed_with_issues" if errors else "completed"
        message = (f"{len(errors)} integrity check(s) still fail; review them before relying on the result."
                   if errors else "Analysis complete.")
    except _Skip:
        pass
    except NoData as exc:
        status = "skipped" if run.trigger == "scheduled" else "failed"
        message = exc.message
    except AIUnavailable as exc:
        message = error = exc.reason
        retryable = True
    except AnalysisFailed as exc:
        message = error = exc.message
        usage, calls = exc.usage, exc.tool_calls
        retryable = True
    except (ValidationFailed, NotFound, ServiceUnavailable) as exc:
        message = error = exc.message
    except Exception as exc:  # noqa: BLE001 - recorded on the run; the job runner records it too
        log.error("analyst_run_failed", run_id=str(run_id), error=str(exc)[:500])
        message, error = "The analysis failed unexpectedly. Try again; if it persists, contact support.", \
            f"{exc.__class__.__name__}: {str(exc)[:1000]}"
    db.rollback()
    run = db.get(AnalystRun, run_id)
    run.stages = stages.finish(failed=status == "failed")
    run.status, run.message, run.error, run.finished_at = status, message, error, _now()
    run.duration_ms = int((time.monotonic() - t0) * 1000)
    run.input_tokens, run.output_tokens = usage
    run.tool_calls = calls
    if outcome is not None:
        run.result, run.checks, run.revised, run.model = outcome.result, outcome.checks, outcome.revised, outcome.model
        if run.result and run.result.get("title"):
            run.title = str(run.result["title"])[:200]
    if usage != (0, 0) or outcome is not None:
        db.add(AIAnalysis(organisation_id=run.organisation_id, agent_code=AGENT, task_code=JOB,
                          subject_type="analyst_run", subject_id=run.id, status="completed" if outcome else "failed",
                          provider="anthropic", model=run.model,
                          context={"request": run.request, "skills": run.skills, "data_used": run.data_used},
                          context_sha256=run.data_fingerprint or "", output=None, warnings=[], error=error,
                          input_tokens=usage[0], output_tokens=usage[1], duration_ms=run.duration_ms,
                          created_by=run.created_by))
    after_run(db, run, retryable=retryable and status == "failed")
    AuditService(db).record("financial_analyst.run_finished", organisation_id=run.organisation_id,
                            actor=ctx.actor, entity_type="analyst_run", entity_id=run.id,
                            details={"status": status, "run_number": run.run_number, "model": run.model,
                                     "tokens": sum(usage), "checks": len(run.checks or []),
                                     "data_fingerprint": run.data_fingerprint})
    db.commit()
    return {"analyst_run_id": str(run.id), "status": status, "message": message}


class _Skip(Exception):
    pass


def _store(run_id: uuid.UUID, **values) -> None:
    with SessionLocal() as s:
        s.execute(update(AnalystRun).where(AnalystRun.id == run_id, AnalystRun.status == "running").values(**values))
        s.commit()
