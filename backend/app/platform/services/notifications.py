"""Outbound email (password resets).

- "console": in development and test the reset link is logged so the flow works without a mail
  server; in production only the fact that a reset was issued is logged, never the link.
- "smtp": sends through your mail server (STARTTLS on 587, implicit TLS on 465, or plain for a
  local relay). Certificates are verified, optionally against SMTP_CA_FILE.
- "disabled": sends nothing.

A delivery failure is logged (without the link) and never shown to the person asking, so the
forgot-password page cannot be used to find out which email addresses have accounts.
"""

from __future__ import annotations

import html
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Protocol

from app.core.config import Settings, get_settings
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


def password_reset_message(s: Settings, email: str, reset_url: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = f"Reset your password for {s.app_name}"
    msg["From"] = formataddr((s.smtp_from_name, s.smtp_from))
    msg["To"] = email
    msg["Message-ID"] = make_msgid(domain=(s.smtp_from or "localhost").split("@")[-1])
    minutes = s.password_reset_minutes
    msg.set_content(
        f"Hello,\n\n"
        f"Someone asked to reset the password for this email address on {s.app_name}.\n\n"
        f"To choose a new password, open this link within {minutes} minutes:\n\n{reset_url}\n\n"
        f"The link works once. If you did not ask for this, ignore this email: your password stays the same.\n\n"
        f"Never share this link. Staff will never ask you for it, for your password, or for any "
        f"internet banking PIN or one-time code.\n")
    app, url = html.escape(s.app_name), html.escape(reset_url, quote=True)
    msg.add_alternative(
        f"""<!doctype html><html><body style="font-family:Arial,sans-serif;font-size:14px;color:#1f2937">
<p>Hello,</p>
<p>Someone asked to reset the password for this email address on {app}.</p>
<p>To choose a new password, open this link within {minutes} minutes:</p>
<p><a href="{url}">Reset my password</a></p>
<p>The link works once. If you did not ask for this, ignore this email: your password stays the same.</p>
<p style="color:#6b7280">Never share this link. Staff will never ask you for it, for your password, or for any
internet banking PIN or one-time code.</p></body></html>""", subtype="html")
    return msg


class SmtpNotifier:
    def __init__(self, s: Settings | None = None):
        self.s = s or get_settings()

    def _context(self) -> ssl.SSLContext:
        return ssl.create_default_context(cafile=self.s.smtp_ca_file) if self.s.smtp_ca_file \
            else ssl.create_default_context()

    def send(self, msg: EmailMessage) -> None:
        s = self.s
        if s.smtp_security == "ssl":
            conn = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=self._context())
        else:
            conn = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
        with conn:
            conn.ehlo()
            if s.smtp_security == "starttls":
                conn.starttls(context=self._context())
                conn.ehlo()
            if s.smtp_username:
                conn.login(s.smtp_username, s.smtp_password or "")
            conn.send_message(msg)

    def send_password_reset(self, email: str, reset_url: str) -> None:
        try:
            self.send(password_reset_message(self.s, email, reset_url))
            log.info("password_reset_email_sent", recipient_domain=email.split("@")[-1])
        except (smtplib.SMTPException, OSError) as exc:
            log.error("password_reset_email_failed", error=exc.__class__.__name__,
                      recipient_domain=email.split("@")[-1])


_notifier: Notifier | None = None


def make_notifier(s: Settings) -> Notifier:
    if s.email_backend == "smtp":
        return SmtpNotifier(s)
    if s.email_backend == "disabled":
        return DisabledNotifier()
    return ConsoleNotifier()


def get_notifier() -> Notifier:
    global _notifier
    if _notifier is None:
        _notifier = make_notifier(get_settings())
    return _notifier


def reset_notifier() -> None:
    global _notifier
    _notifier = None
