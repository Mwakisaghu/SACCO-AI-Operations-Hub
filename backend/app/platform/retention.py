"""Retention: delete stored source files once they are older than the organisation's retention period.

Rule (D-097): an uploaded source file (bank statement or cashbook export) is deleted from storage
when it is older than the organisation's *current* `retention.source_files_days` setting, and no
import batch made from it is still waiting for mapping or acceptance. What is kept: the file's row
(name, size, SHA-256, who uploaded it, when it was purged), every import row with its raw text,
and every transaction and reconciliation built from it. Evidence documents and generated reports
are records of the reconciliation and are not purged.

Every purge is audited per organisation. `dry_run=True` lists what would be deleted and changes
nothing.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.platform.models import ImportBatch, Organisation, UploadedFile
from app.platform.services.audit_service import AuditService
from app.platform.services.settings_service import SettingsService
from app.platform.storage import get_storage

log = get_logger("retention")
SETTING = "retention.source_files_days"
OPEN_BATCH_STATUSES = ("uploaded", "needs_mapping", "validated")
AUDIT_ID_CAP = 1000


@dataclass
class OrgResult:
    organisation_id: uuid.UUID
    code: str
    retention_days: int
    cutoff: datetime
    purged: list[uuid.UUID] = field(default_factory=list)
    skipped_open: int = 0
    errors: list[str] = field(default_factory=list)
    bytes_freed: int = 0


def eligible_files(db: Session, org_id: uuid.UUID, cutoff: datetime) -> tuple[list[UploadedFile], int]:
    base = select(UploadedFile).where(UploadedFile.organisation_id == org_id, UploadedFile.purged_at.is_(None),
                                      UploadedFile.created_at < cutoff)
    open_batch = exists().where(ImportBatch.uploaded_file_id == UploadedFile.id,
                                ImportBatch.status.in_(OPEN_BATCH_STATUSES))
    files = list(db.scalars(base.where(~open_batch).order_by(UploadedFile.created_at, UploadedFile.id)))
    skipped = len(list(db.scalars(base.where(open_batch))))
    return files, skipped


def purge(db: Session, *, now: datetime | None = None, dry_run: bool = False,
          organisation_code: str | None = None) -> list[OrgResult]:
    now = now or datetime.now(UTC)
    storage = get_storage()
    settings = SettingsService(db)
    q = select(Organisation).order_by(Organisation.code)
    if organisation_code:
        q = q.where(Organisation.code == organisation_code)
    results = []
    for org in db.scalars(q).all():
        days = int(settings.value(org.id, SETTING))
        res = OrgResult(org.id, org.code, days, now - timedelta(days=days))
        files, res.skipped_open = eligible_files(db, org.id, res.cutoff)
        for f in files:
            if dry_run:
                res.purged.append(f.id)
                res.bytes_freed += f.size_bytes
                continue
            try:
                storage.delete(f.storage_key)
            except Exception as exc:  # noqa: BLE001 - keep going; report the file
                res.errors.append(f"{f.id}: {exc.__class__.__name__}")
                continue
            f.purged_at = now
            res.purged.append(f.id)
            res.bytes_freed += f.size_bytes
            db.flush()
        if not dry_run and (res.purged or res.errors):
            AuditService(db).record(
                "retention.files_purged", actor=None, organisation_id=org.id, entity_type="organisation",
                entity_id=org.id,
                details={"retention_days": days, "cutoff": res.cutoff.isoformat(), "count": len(res.purged),
                         "bytes": res.bytes_freed, "errors": res.errors[:50],
                         "file_ids": [str(i) for i in res.purged[:AUDIT_ID_CAP]],
                         "file_ids_truncated": len(res.purged) > AUDIT_ID_CAP})
            db.commit()
            log.info("retention_purge", organisation=org.code, purged=len(res.purged), errors=len(res.errors))
        results.append(res)
    return results
