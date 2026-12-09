"""The Financial Analyst's Anthropic connection: settings, the encrypted API key, availability and usage (D-115).

- An organisation's own API key is encrypted with Fernet using a key derived from SECRET_KEY and stored in
  `analyst_settings`. It is decrypted only here, in the backend, when a request is made. API responses carry
  only whether a key is set, where it comes from and its last four characters.
- Without an organisation key, the server key (ANTHROPIC_API_KEY, with AI_ENABLED=true) is used.
- Availability also respects the organisation's AI switch (ai.enabled) and monthly token limit
  (ai.monthly_token_limit), which the analyst's usage counts towards (it records ai_analyses rows).
"""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.financial_analyst.models import AnalystRun, AnalystSettings
from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.platform.ai.anthropic_provider import AnthropicProvider
from app.platform.ai.provider import AIRequest, AIUnavailable
from app.platform.ai.service import AIService, month_start, provider_override
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext

AGENT = "financial_analyst"


def models() -> list[str]:
    return [m.strip() for m in get_settings().financial_analyst_models.split(",") if m.strip()]


def _fernet() -> Fernet:
    digest = hashlib.sha256(b"financial-analyst-api-key:" + get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def settings_row(db: Session, organisation_id, create: bool = False) -> AnalystSettings | None:
    row = db.scalars(select(AnalystSettings).where(AnalystSettings.organisation_id == organisation_id)).first()
    if row is None and create:
        row = AnalystSettings(organisation_id=organisation_id, enabled=True)
        db.add(row)
        db.flush()
    return row


def chosen_model(row: AnalystSettings | None) -> str:
    options = models()
    if row and row.model and row.model in options:
        return row.model
    s = get_settings()
    return s.ai_model if s.ai_model in options or not options else options[0]


class Connection:
    """Resolves the provider for an organisation and reports the connection status."""

    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    def _key(self, row: AnalystSettings | None) -> tuple[str | None, str, str | None]:
        """(key, source, problem). Source: organisation | server | none."""
        if row and row.api_key_encrypted:
            key = decrypt(row.api_key_encrypted)
            if key is None:
                return None, "organisation", ("The stored API key cannot be decrypted (the server's SECRET_KEY has "
                                              "changed). An administrator must enter the key again.")
            return key, "organisation", None
        s = get_settings()
        if s.ai_enabled and s.anthropic_api_key:
            return s.anthropic_api_key, "server", None
        return None, "none", ("No Anthropic API key is configured. An administrator can add one in Financial "
                              "Analyst › Settings.")

    def availability(self) -> tuple[bool, str | None]:
        row = settings_row(self.db, self.ctx.organisation_id)
        if row is not None and not row.enabled:
            return False, "The Financial Analyst is switched off for this organisation (Financial Analyst › Settings)."
        if provider_override() is None:
            _, _, problem = self._key(row)
            if problem:
                return False, problem
        ok, reason = AIService(self.db, self.ctx).availability_for_agent()
        return ok, reason

    def provider(self):
        override = provider_override()
        if override is not None:
            return override
        row = settings_row(self.db, self.ctx.organisation_id)
        key, _, problem = self._key(row)
        if problem:
            raise AIUnavailable(problem)
        return AnthropicProvider(key, chosen_model(row), get_settings().financial_analyst_timeout_seconds)

    def status(self) -> dict:
        row = settings_row(self.db, self.ctx.organisation_id)
        _, source, problem = self._key(row)
        ok, reason = self.availability()
        if provider_override() is not None:
            source = "test"
        return {"available": ok, "reason": reason, "enabled": row.enabled if row else True,
                "model": chosen_model(row), "models": models(), "key_source": source,
                "key_configured": source in ("organisation", "server", "test") and problem is None,
                "key_hint": (f"…{row.api_key_hint}" if row and row.api_key_hint and source == "organisation" else None),
                "key_set_at": row.api_key_set_at.isoformat() if row and row.api_key_set_at else None,
                "last_test": {"at": row.last_test_at.isoformat(), "ok": row.last_test_ok,
                              "message": row.last_test_message} if row and row.last_test_at else None}

    # -- administration (financial_analyst.configure) -------------------------------------------------------------
    def update(self, *, enabled: bool | None = None, model: str | None = None) -> dict:
        row = settings_row(self.db, self.ctx.organisation_id, create=True)
        before = {"enabled": row.enabled, "model": chosen_model(row)}
        if enabled is not None:
            row.enabled = enabled
        if model is not None:
            if model not in models():
                raise ValidationFailed(f"Choose one of: {', '.join(models())}")
            row.model = model
        row.updated_by = self.ctx.actor.user_id
        self.db.flush()
        AuditService(self.db).record("financial_analyst.settings_changed", actor=self.ctx.actor,
                                     organisation_id=self.ctx.organisation_id, entity_type="analyst_settings",
                                     entity_id=row.id,
                                     details={"before": before, "after": {"enabled": row.enabled,
                                                                          "model": chosen_model(row)}})
        self.db.commit()
        return self.status()

    def set_key(self, api_key: str) -> dict:
        key = (api_key or "").strip()
        if not key.startswith("sk-ant-") or len(key) < 20 or len(key) > 300 or any(c.isspace() for c in key):
            raise ValidationFailed("That does not look like an Anthropic API key (it starts with sk-ant-).")
        row = settings_row(self.db, self.ctx.organisation_id, create=True)
        row.api_key_encrypted = encrypt(key)
        row.api_key_hint = key[-4:]
        row.api_key_set_at = datetime.now(UTC)
        row.api_key_set_by = row.updated_by = self.ctx.actor.user_id
        row.last_test_at = row.last_test_ok = row.last_test_message = None
        self.db.flush()
        # The key itself is never audited or logged.
        AuditService(self.db).record("financial_analyst.api_key_set", actor=self.ctx.actor,
                                     organisation_id=self.ctx.organisation_id, entity_type="analyst_settings",
                                     entity_id=row.id, details={"hint": f"…{row.api_key_hint}"})
        self.db.commit()
        return self.status()

    def clear_key(self) -> dict:
        row = settings_row(self.db, self.ctx.organisation_id)
        if row and row.api_key_encrypted:
            row.api_key_encrypted = row.api_key_hint = row.api_key_set_at = None
            row.last_test_at = row.last_test_ok = row.last_test_message = None
            row.updated_by = self.ctx.actor.user_id
            AuditService(self.db).record("financial_analyst.api_key_removed", actor=self.ctx.actor,
                                         organisation_id=self.ctx.organisation_id, entity_type="analyst_settings",
                                         entity_id=row.id)
            self.db.commit()
        return self.status()

    def test(self) -> dict:
        """A minimal real request (a few tokens) with the configured key and model."""
        row = settings_row(self.db, self.ctx.organisation_id, create=True)
        try:
            provider = self.provider()
            provider.complete(AIRequest(system="Connection test.", user_content="Reply ok=true.",
                                        output_name="connection_test", output_description="Connection test",
                                        output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}},
                                                       "required": ["ok"]}, max_tokens=50))
            ok, message = True, f"Connected to Anthropic ({chosen_model(row)})."
        except AIUnavailable as exc:
            ok, message = False, exc.reason.replace("Check ANTHROPIC_API_KEY.", "Check the API key.")
        row.last_test_at, row.last_test_ok, row.last_test_message = datetime.now(UTC), ok, message
        AuditService(self.db).record("financial_analyst.connection_tested", actor=self.ctx.actor,
                                     organisation_id=self.ctx.organisation_id, entity_type="analyst_settings",
                                     entity_id=row.id, details={"ok": ok})
        self.db.commit()
        return {"ok": ok, "message": message, "status": self.status()}

    def usage(self) -> dict:
        org = AnalystRun.organisation_id == self.ctx.organisation_id
        since = month_start()
        q = select(func.count(), func.coalesce(func.sum(AnalystRun.input_tokens), 0),
                   func.coalesce(func.sum(AnalystRun.output_tokens), 0))
        month = self.db.execute(q.where(org, AnalystRun.created_at >= since)).first()
        total = self.db.execute(q.where(org)).first()
        ai = AIService(self.db, self.ctx).usage(1)["this_month"]
        return {"this_month": {"runs": month[0], "input_tokens": int(month[1]), "output_tokens": int(month[2])},
                "all_time": {"runs": total[0], "input_tokens": int(total[1]), "output_tokens": int(total[2])},
                "organisation_ai_this_month": ai}
