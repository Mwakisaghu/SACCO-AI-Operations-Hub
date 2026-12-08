"""The organisation's reporting template: the built-in default until it is customised, then versions."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.financial_reporting.domain.template import (
    DEFAULT_CODE,
    DEFAULT_VERSION,
    default_template,
    template_problems,
)
from app.agents.financial_reporting.models import FrTemplate
from app.core.errors import ValidationFailed
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext


def current_template(db: Session, organisation_id: uuid.UUID) -> tuple[dict, str]:
    """(config, version label). The label names exactly what a run used."""
    row = db.scalars(select(FrTemplate).where(FrTemplate.organisation_id == organisation_id,
                                              FrTemplate.is_current.is_(True))).first()
    if row is None:
        return default_template(), f"{DEFAULT_CODE}@{DEFAULT_VERSION}"
    return row.config, f"custom@{row.version}"


class TemplateService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    def current(self) -> dict:
        config, label = current_template(self.db, self.ctx.organisation_id)
        row = self._current_row()
        return {"version": label, "is_default": row is None, "config": config,
                "updated_at": row.created_at.isoformat() if row else None, "change_note": row.change_note if row else None}

    def versions(self) -> list[dict]:
        rows = self.db.scalars(select(FrTemplate).where(FrTemplate.organisation_id == self.ctx.organisation_id)
                               .order_by(FrTemplate.version.desc())).all()
        return [{"version": f"custom@{r.version}", "name": r.name, "is_current": r.is_current,
                 "change_note": r.change_note, "created_at": r.created_at.isoformat()} for r in rows]

    def save(self, config: dict, note: str | None, *, reset: bool = False) -> dict:
        if reset:
            config = default_template()
        problems = template_problems(config)
        if problems:
            raise ValidationFailed("The template has problems: " + "; ".join(problems[:10]),
                                   details={"problems": problems})
        config = {**config, "validation_status": "default" if reset else "custom"}
        current = self._current_row(lock=True)
        version = (self.db.scalar(select(func.max(FrTemplate.version)).where(
            FrTemplate.organisation_id == self.ctx.organisation_id)) or 0) + 1
        if current:
            current.is_current = False
            self.db.flush()
        row = FrTemplate(organisation_id=self.ctx.organisation_id, version=version, is_current=True,
                         name=str(config.get("name"))[:150], config=config,
                         change_note=(note or ("Reset to the built-in default" if reset else None)),
                         created_by=self.ctx.actor.user_id)
        self.db.add(row)
        self.db.flush()
        AuditService(self.db).record("financial_reporting.template_saved", actor=self.ctx.actor,
                                     organisation_id=self.ctx.organisation_id, entity_type="fr_template",
                                     entity_id=row.id, details={"version": version, "reset": reset, "note": note})
        self.db.commit()
        return self.current()

    def _current_row(self, lock: bool = False) -> FrTemplate | None:
        q = select(FrTemplate).where(FrTemplate.organisation_id == self.ctx.organisation_id,
                                     FrTemplate.is_current.is_(True))
        if lock:
            q = q.with_for_update()
        return self.db.scalars(q).first()
