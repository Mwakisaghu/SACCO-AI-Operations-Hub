"""Job runner for operation runs (PostgreSQL-backed; no extra infrastructure).

Handlers are contributed by agents via their manifest: ``jobs = {"run_type": handler}``.
A handler is ``handler(db, run, progress) -> dict summary``; it must be deterministic for
its inputs and may call ``progress(percent, message)``.

Execution modes (JOB_MODE):
  background  run in the API process right after the response (default; fine for one API instance)
  worker      leave runs queued; ``python -m app.cli run-worker`` claims them with
              SELECT ... FOR UPDATE SKIP LOCKED (safe with several workers/replicas)
  inline      run during the request (tests, scripts)
"""

import os
import socket
import time
import traceback
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFound, ValidationFailed
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.platform.models import OperationRun
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext

log = get_logger("jobs")
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"


def _now() -> datetime:
    return datetime.now(UTC)


def handler_for(run: OperationRun):
    from app.agents.registry import get_agent

    agent = get_agent(run.agent_code)
    if agent is None or run.run_type not in agent.jobs:
        raise ValidationFailed(f"No handler for {run.agent_code}/{run.run_type}")
    return agent.jobs[run.run_type]


def enqueue(db: Session, ctx: OrgContext, *, agent_code: str, run_type: str, config: dict, inputs: dict) -> OperationRun:
    run = OperationRun(organisation_id=ctx.organisation_id, agent_code=agent_code, run_type=run_type,
                       status="queued", config=config, inputs=inputs, created_by=ctx.actor.user_id)
    handler_for(run)  # fail fast if nothing can execute it
    db.add(run)
    db.flush()
    AuditService(db).record("operation_run.queued", actor=ctx.actor, organisation_id=ctx.organisation_id,
                            entity_type="operation_run", entity_id=run.id,
                            details={"agent": agent_code, "run_type": run_type})
    return run


def dispatch(run_id: uuid.UUID, background_tasks=None) -> None:
    mode = get_settings().job_mode
    if mode == "inline" or (mode == "background" and background_tasks is None):
        execute(run_id)
    elif mode == "background":
        background_tasks.add_task(execute, run_id)
    # worker mode: nothing to do; a worker will claim it


def execute(run_id: uuid.UUID) -> None:
    """Claim and execute one queued run in its own database sessions."""
    with SessionLocal() as db:
        claimed = db.execute(
            update(OperationRun).where(OperationRun.id == run_id, OperationRun.status == "queued")
            .values(status="running", started_at=_now(), heartbeat_at=_now(), worker=WORKER_ID,
                    attempts=OperationRun.attempts + 1, progress=1, progress_message="Started")
            .returning(OperationRun.id)).first()
        db.commit()
        if not claimed:
            return
    _run(run_id)


def _run(run_id: uuid.UUID) -> None:
    def progress(pct: int, message: str) -> None:
        with SessionLocal() as pdb:
            pdb.execute(update(OperationRun).where(OperationRun.id == run_id, OperationRun.status == "running")
                        .values(progress=max(1, min(99, int(pct))), progress_message=message[:300], heartbeat_at=_now()))
            pdb.commit()

    with SessionLocal() as db:
        run = db.get(OperationRun, run_id)
        try:
            summary = handler_for(run)(db, run, progress) or {}
            run = db.get(OperationRun, run_id)
            run.status, run.summary, run.progress, run.progress_message = "completed", summary, 100, "Completed"
            run.finished_at = _now()
            AuditService(db).record("operation_run.completed", organisation_id=run.organisation_id,
                                    entity_type="operation_run", entity_id=run.id, details={"summary": summary})
            db.commit()
            log.info("operation_run_completed", run_id=str(run_id), agent=run.agent_code, run_type=run.run_type)
        except Exception as exc:  # noqa: BLE001 - record any failure on the run
            db.rollback()
            msg = exc.message if hasattr(exc, "message") else f"{exc.__class__.__name__}: {exc}"
            log.error("operation_run_failed", run_id=str(run_id), error=msg, trace=traceback.format_exc()[-2000:])
            with SessionLocal() as fdb:
                r = fdb.get(OperationRun, run_id)
                r.status, r.error, r.finished_at, r.progress_message = "failed", msg[:4000], _now(), "Failed"
                AuditService(fdb).record("operation_run.failed", organisation_id=r.organisation_id,
                                         entity_type="operation_run", entity_id=r.id, details={"error": msg[:500]})
                fdb.commit()


def get_run(db: Session, ctx: OrgContext, run_id: uuid.UUID) -> OperationRun:
    r = db.scalars(select(OperationRun).where(OperationRun.id == run_id,
                                               OperationRun.organisation_id == ctx.organisation_id)).first()
    if r is None:
        raise NotFound("Run not found")
    return r


def recover_stale(db: Session) -> int:
    """Mark runs whose worker stopped heart-beating as failed (they can be re-run)."""
    cutoff = _now() - timedelta(minutes=get_settings().job_stale_minutes)
    rows = db.execute(update(OperationRun).where(OperationRun.status == "running", OperationRun.heartbeat_at < cutoff)
                      .values(status="failed", finished_at=_now(),
                              error="The worker stopped responding; run again").returning(OperationRun.id)).all()
    db.commit()
    return len(rows)


def worker_loop(poll_seconds: float = 2.0, once: bool = False, scheduler: bool = False,
                tick_seconds: float = 60.0) -> int:
    """Claim queued runs one at a time (FOR UPDATE SKIP LOCKED) and execute them. With `scheduler`, also
    call the platform scheduler's tick every `tick_seconds` (D-112), so one worker process is enough."""
    done = 0
    last_tick = 0.0
    while True:
        if scheduler and time.monotonic() - last_tick >= tick_seconds:
            from app.platform.scheduler import tick

            tick()
            last_tick = time.monotonic()
        with SessionLocal() as db:
            recover_stale(db)
            row = db.execute(select(OperationRun.id).where(OperationRun.status == "queued")
                             .order_by(OperationRun.created_at).limit(1).with_for_update(skip_locked=True)).first()
            if row:
                db.execute(update(OperationRun).where(OperationRun.id == row.id)
                           .values(status="running", started_at=_now(), heartbeat_at=_now(), worker=WORKER_ID,
                                   attempts=OperationRun.attempts + 1, progress=1, progress_message="Started"))
                db.commit()
        if row:
            _run(row.id)
            done += 1
        elif once:
            return done
        else:
            time.sleep(poll_seconds)
        if once and not row:
            return done
