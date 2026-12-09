"""Platform scheduler (D-112): calls every agent's periodic hooks once per tick.

A hook decides what is due (for example a scheduled analysis or newly imported financial data), queues operation runs
through the job runner and returns how many it queued. Execution follows JOB_MODE: in `worker` mode the
runs stay queued for `run-worker`; otherwise the scheduler process executes them itself. Hooks must be safe
to call from several scheduler processes at once (they claim due work with SELECT ... FOR UPDATE SKIP LOCKED).

  python -m app.cli run-scheduler            # loop, one tick a minute
  python -m app.cli run-scheduler --once     # one tick (for cron)
  python -m app.cli run-worker               # also ticks the scheduler (unless --no-scheduler)
"""

from __future__ import annotations

import time
import traceback
from datetime import UTC, datetime

from app.core.logging import get_logger

log = get_logger("scheduler")


def tick(now: datetime | None = None) -> int:
    from app.agents.registry import all_agents

    now = now or datetime.now(UTC)
    queued = 0
    for agent in all_agents():
        for name, hook in agent.periodic.items():
            try:
                n = int(hook(now) or 0)
                queued += n
                if n:
                    log.info("scheduler_queued", agent=agent.code, hook=name, runs=n)
            except Exception as exc:  # noqa: BLE001 - one failing hook must not stop the others
                log.error("scheduler_hook_failed", agent=agent.code, hook=name, error=str(exc)[:500],
                          trace=traceback.format_exc()[-2000:])
    return queued


def scheduler_loop(interval_seconds: float = 60.0, once: bool = False) -> int:
    total = 0
    while True:
        total += tick()
        if once:
            return total
        time.sleep(interval_seconds)
