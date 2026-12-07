"""Deliverables framework: store generated files with checksums, list them, download them audited (D-088).

Agents build the bytes deterministically; this service stores them in platform storage, records the
row in `generated_reports`, and audits generation and every download. Nothing here interprets the
content.
"""

from __future__ import annotations

import hashlib
import json
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.platform.models import GeneratedReport, User
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext
from app.platform.storage import get_storage


def fingerprint(data) -> str:
    """Stable SHA-256 of any JSON-serialisable state."""
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


class DeliverableService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx
        self.audit = AuditService(db)

    def store(self, *, agent_code: str, subject_type: str, subject_id: uuid.UUID, kind: str, file_name: str,
              content_type: str, extension: str, data: bytes, parameters: dict, summary: dict,
              source_fingerprint: str) -> GeneratedReport:
        key = get_storage().save(self.ctx.organisation_id, extension, data)
        row = GeneratedReport(organisation_id=self.ctx.organisation_id, agent_code=agent_code,
                              subject_type=subject_type, subject_id=subject_id, kind=kind, file_name=file_name,
                              content_type=content_type, size_bytes=len(data),
                              sha256=hashlib.sha256(data).hexdigest(), storage_key=key,
                              parameters=json.loads(json.dumps(parameters, default=str)),
                              summary=json.loads(json.dumps(summary, default=str)),
                              source_fingerprint=source_fingerprint, created_by=self.ctx.actor.user_id)
        self.db.add(row)
        self.db.flush()
        self.audit.record("report.generated", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type=subject_type, entity_id=subject_id,
                          details={"report_id": str(row.id), "kind": kind, "file_name": file_name,
                                   "sha256": row.sha256, "size": row.size_bytes})
        return row

    def list(self, *, agent_code: str, subject_type: str | None = None, subject_ids: list[uuid.UUID] | None = None,
             kind: str | None = None, limit: int = 200) -> list[GeneratedReport]:
        q = select(GeneratedReport).where(GeneratedReport.organisation_id == self.ctx.organisation_id,
                                          GeneratedReport.agent_code == agent_code)
        if subject_type:
            q = q.where(GeneratedReport.subject_type == subject_type)
        if subject_ids is not None:
            q = q.where(GeneratedReport.subject_id.in_(subject_ids))
        if kind:
            q = q.where(GeneratedReport.kind == kind)
        return list(self.db.scalars(q.order_by(GeneratedReport.created_at.desc(), GeneratedReport.id).limit(limit)))

    def get(self, report_id: uuid.UUID, agent_code: str) -> GeneratedReport:
        r = self.db.scalars(select(GeneratedReport).where(
            GeneratedReport.id == report_id, GeneratedReport.organisation_id == self.ctx.organisation_id,
            GeneratedReport.agent_code == agent_code)).first()
        if r is None:
            raise NotFound("Report not found")
        return r

    def download(self, report_id: uuid.UUID, agent_code: str) -> tuple[GeneratedReport, bytes]:
        r = self.get(report_id, agent_code)
        data = get_storage().read(r.storage_key)
        if hashlib.sha256(data).hexdigest() != r.sha256:
            raise Conflict("The stored report does not match its recorded checksum. It may have been altered.")
        self.audit.record("report.downloaded", actor=self.ctx.actor, organisation_id=self.ctx.organisation_id,
                          entity_type=r.subject_type, entity_id=r.subject_id,
                          details={"report_id": str(r.id), "kind": r.kind, "file_name": r.file_name})
        self.db.commit()
        return r, data

    def user_names(self, rows: list[GeneratedReport]) -> dict:
        ids = {r.created_by for r in rows if r.created_by}
        return {u.id: u.full_name for u in self.db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
