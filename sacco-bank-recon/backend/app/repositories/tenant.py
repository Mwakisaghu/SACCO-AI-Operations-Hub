"""Tenant-scoped repository.

All reads of organisation-owned tables go through TenantRepository, which always
adds `organisation_id = :org` (and excludes soft-deleted rows). A row belonging
to another organisation is indistinguishable from a missing row: callers get
NotFound, never a 403 that would confirm the row exists.
"""

import uuid
from collections.abc import Sequence
from typing import Generic, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound

T = TypeVar("T")


class TenantRepository(Generic[T]):
    def __init__(self, db: Session, model: type[T], organisation_id: uuid.UUID):
        self.db = db
        self.model = model
        self.organisation_id = organisation_id

    def _base(self) -> Select:
        stmt = select(self.model).where(self.model.organisation_id == self.organisation_id)
        if hasattr(self.model, "deleted_at"):
            stmt = stmt.where(self.model.deleted_at.is_(None))
        return stmt

    def query(self) -> Select:
        return self._base()

    def get(self, entity_id: uuid.UUID) -> T:
        row = self.db.scalars(self._base().where(self.model.id == entity_id)).first()
        if row is None:
            raise NotFound(f"{self.model.__name__} not found")
        return row

    def list(self, stmt: Select | None = None, *, limit: int = 100, offset: int = 0) -> Sequence[T]:
        stmt = stmt if stmt is not None else self._base()
        return self.db.scalars(stmt.limit(limit).offset(offset)).all()

    def count(self, stmt: Select | None = None) -> int:
        stmt = stmt if stmt is not None else self._base()
        return self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    def add(self, entity: T) -> T:
        entity.organisation_id = self.organisation_id
        self.db.add(entity)
        self.db.flush()
        return entity
