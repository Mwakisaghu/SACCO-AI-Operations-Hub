"""Effective settings = catalogue defaults overlaid with organisation overrides."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.platform.models import SystemSetting
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext
from app.platform.settings_catalogue import all_setting_defs


class SettingsService:
    def __init__(self, db: Session):
        self.db = db

    def effective(self, organisation_id, prefix: str | None = None) -> dict[str, dict]:
        defs = all_setting_defs()
        out = {k: {"value": d.default, "description": d.description, "kind": d.kind,
                   "min": None if d.min is None else str(d.min), "max": None if d.max is None else str(d.max),
                   "overridden": False} for k, d in defs.items()}
        overrides = self.db.scalars(select(SystemSetting).where(SystemSetting.organisation_id == organisation_id))
        for r in overrides:
            if r.key in out:
                out[r.key]["value"] = r.value.get("value")
                out[r.key]["overridden"] = True
        if prefix:
            out = {k: v for k, v in out.items() if k.startswith(prefix)}
        return dict(sorted(out.items()))

    def value(self, organisation_id, key: str):
        return self.effective(organisation_id)[key]["value"]

    def set(self, ctx: OrgContext, key: str, value, reason: str | None = None) -> dict[str, dict]:
        defs = all_setting_defs()
        if key not in defs:
            raise ValidationFailed(f"Unknown setting '{key}'")
        clean = defs[key].clean(key, value)
        before = self.value(ctx.organisation_id, key)
        row = self.db.scalars(select(SystemSetting).where(
            SystemSetting.organisation_id == ctx.organisation_id, SystemSetting.key == key)).first()
        if row is None:
            self.db.add(SystemSetting(organisation_id=ctx.organisation_id, key=key, value={"value": clean},
                                      description=defs[key].description))
        else:
            row.value = {"value": clean}
        AuditService(self.db).record("settings.updated", actor=ctx.actor, organisation_id=ctx.organisation_id,
                                     entity_type="system_setting", entity_id=key, reason=reason,
                                     details={"key": key, "before": before, "after": clean})
        self.db.commit()
        return self.effective(ctx.organisation_id)
