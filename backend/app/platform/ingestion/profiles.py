"""Versioned mapping profiles (Mapping Studio)."""

import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.platform.ingestion.mapping import MappingConfig, header_fingerprint
from app.platform.ingestion.schemas import AMOUNT_FIELDS, get_schema
from app.platform.models import ImportProfile
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext


class ProfileService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db = db
        self.ctx = ctx
        self.audit = AuditService(db)

    def _q(self):
        return select(ImportProfile).where(ImportProfile.organisation_id == self.ctx.organisation_id)

    def list_current(self, target_schema: str | None = None, include_retired: bool = False) -> list[ImportProfile]:
        q = self._q().where(ImportProfile.is_current.is_(True))
        if target_schema:
            q = q.where(ImportProfile.target_schema == target_schema)
        if not include_retired:
            q = q.where(ImportProfile.retired.is_(False))
        return list(self.db.scalars(q.order_by(ImportProfile.name)))

    def versions(self, profile_key: uuid.UUID) -> list[ImportProfile]:
        rows = list(self.db.scalars(self._q().where(ImportProfile.profile_key == profile_key)
                                    .order_by(ImportProfile.version.desc())))
        if not rows:
            raise NotFound("Mapping profile not found")
        return rows

    def get(self, profile_id: uuid.UUID) -> ImportProfile:
        p = self.db.scalars(self._q().where(ImportProfile.id == profile_id)).first()
        if p is None:
            raise NotFound("Mapping profile not found")
        return p

    def current(self, profile_key: uuid.UUID) -> ImportProfile:
        p = self.db.scalars(self._q().where(ImportProfile.profile_key == profile_key,
                                            ImportProfile.is_current.is_(True))).first()
        if p is None:
            raise NotFound("Mapping profile not found")
        return p

    def find_for_headers(self, target_schema: str, headers: list[str]) -> ImportProfile | None:
        fp = header_fingerprint(headers)
        return self.db.scalars(self._q().where(
            ImportProfile.target_schema == target_schema, ImportProfile.header_fingerprint == fp,
            ImportProfile.is_current.is_(True), ImportProfile.retired.is_(False),
        ).order_by(ImportProfile.updated_at.desc())).first()

    def _validate(self, target_schema: str, config: MappingConfig) -> None:
        schema = get_schema(target_schema)
        unknown = [f for f in config.columns if schema.field(f) is None]
        if unknown:
            raise ValidationFailed(f"Unknown fields for {schema.name}: {unknown}")
        missing = [f.label for f in schema.fields
                   if f.required and f.name not in AMOUNT_FIELDS and f.name not in config.columns]
        if missing:
            raise ValidationFailed(f"Required fields not mapped: {missing}")

    def create(self, *, target_schema: str, name: str, headers: list[str], config: MappingConfig,
               note: str | None = None) -> ImportProfile:
        self._validate(target_schema, config)
        name = name.strip()
        if not name:
            raise ValidationFailed("Profile name is required")
        p = ImportProfile(organisation_id=self.ctx.organisation_id, profile_key=uuid.uuid4(),
                          target_schema=target_schema, name=name, version=1, is_current=True,
                          header_fingerprint=header_fingerprint(headers), sample_headers=headers,
                          config=config.model_dump(), change_note=note, created_by=self.ctx.actor.user_id)
        self.db.add(p)
        self.db.flush()
        self.audit.record("mapping_profile.created", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="import_profile", entity_id=p.profile_key,
                          details={"name": name, "target_schema": target_schema, "version": 1})
        return p

    def new_version(self, profile_key: uuid.UUID, *, config: MappingConfig, name: str | None = None,
                    headers: list[str] | None = None, note: str | None = None) -> ImportProfile:
        cur = self.current(profile_key)
        self._validate(cur.target_schema, config)
        self.db.execute(update(ImportProfile).where(ImportProfile.id == cur.id).values(is_current=False))
        hdrs = headers if headers is not None else cur.sample_headers
        p = ImportProfile(organisation_id=self.ctx.organisation_id, profile_key=cur.profile_key,
                          target_schema=cur.target_schema, name=(name or cur.name).strip(),
                          version=cur.version + 1, is_current=True, retired=cur.retired,
                          header_fingerprint=header_fingerprint(hdrs), sample_headers=hdrs,
                          config=config.model_dump(), change_note=note, created_by=self.ctx.actor.user_id)
        self.db.add(p)
        self.db.flush()
        self.audit.record("mapping_profile.versioned", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type="import_profile", entity_id=cur.profile_key, reason=note,
                          details={"from_version": cur.version, "to_version": p.version,
                                   "before": cur.config, "after": p.config})
        return p

    def set_retired(self, profile_key: uuid.UUID, retired: bool, reason: str | None) -> ImportProfile:
        cur = self.current(profile_key)
        self.db.execute(update(ImportProfile).where(ImportProfile.organisation_id == self.ctx.organisation_id,
                                                    ImportProfile.profile_key == profile_key)
                        .values(retired=retired))
        self.audit.record("mapping_profile.retired" if retired else "mapping_profile.restored", actor=self.ctx.actor,
                          organisation_id=self.ctx.organisation_id, entity_type="import_profile",
                          entity_id=profile_key, reason=reason)
        self.db.flush()
        self.db.refresh(cur)
        return cur
