"""Effective settings = global defaults overlaid with organisation overrides."""

from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import SystemSetting
from app.services.audit_service import AuditService
from app.services.context import OrgContext
from app.services.seed_service import DEFAULT_SETTINGS

_DECIMAL_KEYS = {"matching.amount_tolerance", "matching.description_similarity_threshold",
                 "reconciliation.balance_precision"}
_INT_KEYS = {"matching.date_tolerance_days", "matching.max_group_size", "retention.source_files_days"}


def _validate(key: str, value) -> object:
    if key not in DEFAULT_SETTINGS:
        raise ValidationFailed(f"Unknown setting '{key}'")
    if key in _DECIMAL_KEYS:
        try:
            d = Decimal(str(value))
        except InvalidOperation as exc:
            raise ValidationFailed(f"{key} must be a decimal") from exc
        if d < 0 or (key == "matching.description_similarity_threshold" and d > 1):
            raise ValidationFailed(f"{key} is out of range")
        return str(d)
    if key in _INT_KEYS:
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValidationFailed(f"{key} must be a non-negative integer")
        if key == "matching.max_group_size" and not 2 <= value <= 20:
            raise ValidationFailed("matching.max_group_size must be between 2 and 20")
        return value
    return value


class SettingsService:
    def __init__(self, db: Session):
        self.db = db

    def effective(self, organisation_id) -> dict[str, dict]:
        rows = self.db.scalars(select(SystemSetting).where(
            (SystemSetting.organisation_id.is_(None)) | (SystemSetting.organisation_id == organisation_id)
        )).all()
        out: dict[str, dict] = {}
        for r in sorted(rows, key=lambda r: r.organisation_id is not None):  # globals first, overrides win
            out[r.key] = {"value": r.value.get("value"), "description": r.description or
                          out.get(r.key, {}).get("description"), "overridden": r.organisation_id is not None}
        return out

    def set(self, ctx: OrgContext, key: str, value, reason: str | None = None) -> dict[str, dict]:
        clean = _validate(key, value)
        row = self.db.scalars(select(SystemSetting).where(
            SystemSetting.organisation_id == ctx.organisation_id, SystemSetting.key == key)).first()
        before = self.effective(ctx.organisation_id).get(key, {}).get("value")
        if row is None:
            row = SystemSetting(organisation_id=ctx.organisation_id, key=key, value={"value": clean},
                                description=DEFAULT_SETTINGS[key][1])
            self.db.add(row)
        else:
            row.value = {"value": clean}
        AuditService(self.db).record("settings.updated", actor=ctx.actor, organisation_id=ctx.organisation_id,
                                     entity_type="system_setting", entity_id=key, reason=reason,
                                     details={"key": key, "before": before, "after": clean})
        self.db.commit()
        return self.effective(ctx.organisation_id)
