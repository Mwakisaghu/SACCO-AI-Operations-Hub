"""Per-address rate limit for unauthenticated authentication endpoints (D-098).

Defence in depth next to the per-account lockout: one address cannot try many accounts, request
endless reset emails or guess reset tokens. A sliding one-minute window per client address and
endpoint group, kept in memory in each API process. With several API replicas, also set a limit on
the reverse proxy or load balancer (docs/SECURITY_REVIEW.md).
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

WINDOW = 60.0
_lock = threading.Lock()
_hits: dict[tuple[str, str], deque] = defaultdict(deque)


def client_address(request: Request) -> str:
    # uvicorn has already applied X-Forwarded-For from trusted proxies (FORWARDED_ALLOW_IPS).
    return request.client.host if request.client else "unknown"


def check(group: str, request: Request) -> None:
    limit = get_settings().auth_rate_limit_per_minute
    if limit <= 0:
        return
    key = (group, client_address(request))
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > WINDOW:
            q.popleft()
        if len(q) >= limit:
            retry = max(1, int(WINDOW - (now - q[0])) + 1)
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                                detail="Too many attempts from this address. Wait a minute and try again.",
                                headers={"Retry-After": str(retry)})
        q.append(now)
        if len(_hits) > 50_000:            # bound memory: drop idle keys
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > WINDOW][:10_000]:
                _hits.pop(k, None)


def limited(group: str):
    def dependency(request: Request) -> None:
        check(group, request)

    return dependency


def reset() -> None:
    """For tests."""
    with _lock:
        _hits.clear()
