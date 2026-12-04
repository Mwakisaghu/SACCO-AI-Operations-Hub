import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.platform.models import AuditLog
from app.platform.services.context import Actor


def _jsonable(value):
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, Decimal):
        return str(value)  # never float
    if isinstance(value, uuid.UUID | datetime | date | time):
        return str(value)
    return value


class AuditService:
    def __init__(self, db: Session):
        self.db = db

    def record(
        self,
        action: str,
        *,
        actor: Actor | None = None,
        organisation_id: uuid.UUID | None = None,
        entity_type: str | None = None,
        entity_id: uuid.UUID | str | None = None,
        reason: str | None = None,
        details: dict | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            action=action,
            organisation_id=organisation_id,
            actor_user_id=actor.user_id if actor else None,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id else None,
            reason=reason,
            details=_jsonable(details or {}),
            ip_address=actor.ip_address if actor else None,
        )
        self.db.add(entry)
        self.db.flush()
        return entry

    def list(self, organisation_id: uuid.UUID, *, action: str | None = None, entity_type: str | None = None,
             entity_id: str | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
             limit: int = 50, offset: int = 0):
        stmt = select(AuditLog).where(AuditLog.organisation_id == organisation_id)
        if action:
            stmt = stmt.where(AuditLog.action == action)
        if entity_type:
            stmt = stmt.where(AuditLog.entity_type == entity_type)
        if entity_id:
            stmt = stmt.where(AuditLog.entity_id == entity_id)
        if date_from:
            stmt = stmt.where(AuditLog.occurred_at >= date_from)
        if date_to:
            stmt = stmt.where(AuditLog.occurred_at <= date_to)
        stmt = stmt.order_by(AuditLog.occurred_at.desc(), AuditLog.id)
        return self.db.scalars(stmt.limit(limit).offset(offset)).all()
