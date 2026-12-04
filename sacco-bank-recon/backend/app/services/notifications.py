"""Pluggable outbound notifications (password reset emails).

"console": in development/test the reset link is logged so the flow can be used
without an SMTP server; in production only the fact that a reset was issued is
logged, never the link. "smtp" is a documented extension point (see README).
"""

from typing import Protocol

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger("notifications")


class Notifier(Protocol):
    def send_password_reset(self, email: str, reset_url: str) -> None: ...


class ConsoleNotifier:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []  # inspected by tests

    def send_password_reset(self, email: str, reset_url: str) -> None:
        self.sent.append((email, reset_url))
        if get_settings().environment == "production":
            log.info("password_reset_issued", recipient_domain=email.split("@")[-1])
        else:
            log.info("password_reset_issued_dev", recipient=email, reset_url=reset_url)


class DisabledNotifier:
    def send_password_reset(self, email: str, reset_url: str) -> None:
        log.warning("password_reset_email_disabled")


_notifier: Notifier | None = None


def get_notifier() -> Notifier:
    global _notifier
    if _notifier is None:
        backend = get_settings().email_backend
        if backend == "console":
            _notifier = ConsoleNotifier()
        elif backend == "disabled":
            _notifier = DisabledNotifier()
        else:
            raise RuntimeError("EMAIL_BACKEND=smtp is not configured in this release; use console or disabled")
    return _notifier
