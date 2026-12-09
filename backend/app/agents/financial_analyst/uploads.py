"""Supporting files uploaded to the Financial Analyst (CSV, TXT, XLSX, XLS).

The platform's upload safety applies (format decided from the bytes, macro-enabled workbooks rejected, size
limit). The original file is kept in platform storage with its SHA-256; the cell values are extracted as text
(at most MAX_ROWS rows and MAX_COLS columns) for Claude to read. Formulas are never evaluated (cached values
are read).
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.financial_analyst.models import AnalystUpload
from app.core.errors import NotFound, ValidationFailed
from app.platform.ingestion.files import detect_file
from app.platform.ingestion.readers import read_csv, read_xls, read_xlsx
from app.platform.services.audit_service import AuditService
from app.platform.services.context import OrgContext
from app.platform.storage import get_storage

MAX_ROWS = 5000
MAX_COLS = 40
MAX_CELL = 200


def _cell(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == datetime.min.time() else v.isoformat(sep=" ")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float):
        return format(Decimal(repr(v)).normalize(), "f")
    s = str(v).strip()
    return s[:MAX_CELL] if s else None


class UploadService:
    def __init__(self, db: Session, ctx: OrgContext):
        self.db, self.ctx = db, ctx

    def upload(self, filename: str, data: bytes, description: str | None = None) -> AnalystUpload:
        det = detect_file(filename, data)
        if det.format not in ("csv", "txt", "xlsx", "xls"):
            raise ValidationFailed("Upload a spreadsheet or delimited text file (.xlsx, .xls, .csv or .txt).")
        sheet = None
        try:
            if det.format == "xlsx":
                rows, sheet, _ = read_xlsx(data, None)
            elif det.format == "xls":
                rows, sheet, _ = read_xls(data, None)
            else:
                rows = read_csv(data)
        except ValidationFailed:
            raise
        except Exception as exc:
            raise ValidationFailed("The file could not be read. Check that it is a valid spreadsheet or CSV file.") \
                from exc
        rows = [[_cell(c) for c in r[:MAX_COLS]] for r in rows if any(c not in (None, "") for c in r)]
        if not rows:
            raise ValidationFailed("The file has no data")
        headers = [h or f"Column {i + 1}" for i, h in enumerate(rows[0])]
        body = rows[1:]
        truncated = len(body) > MAX_ROWS
        body = body[:MAX_ROWS]
        key = get_storage().save(self.ctx.organisation_id, det.extension, data)
        u = AnalystUpload(organisation_id=self.ctx.organisation_id, file_name=filename[:255],
                          description=(description or "").strip()[:300] or None, file_format=det.format,
                          size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), storage_key=key,
                          sheet_name=sheet, headers=headers, rows=body, row_count=len(body), truncated=truncated,
                          created_by=self.ctx.actor.user_id)
        self.db.add(u)
        self.db.flush()
        AuditService(self.db).record("financial_analyst.file_uploaded", actor=self.ctx.actor,
                                     organisation_id=self.ctx.organisation_id, entity_type="analyst_upload",
                                     entity_id=u.id, details={"file_name": u.file_name, "sha256": u.sha256,
                                                              "rows": u.row_count, "truncated": truncated})
        self.db.commit()
        return u

    def _get(self, upload_id: uuid.UUID) -> AnalystUpload:
        u = self.db.scalars(select(AnalystUpload).where(AnalystUpload.id == upload_id,
                                                        AnalystUpload.organisation_id == self.ctx.organisation_id,
                                                        AnalystUpload.deleted_at.is_(None))).first()
        if u is None:
            raise NotFound("File not found")
        return u

    @staticmethod
    def out(u: AnalystUpload, preview: bool = False) -> dict:
        d = {"id": str(u.id), "file_name": u.file_name, "description": u.description, "format": u.file_format,
             "size_bytes": u.size_bytes, "sha256": u.sha256, "sheet": u.sheet_name, "rows": u.row_count,
             "columns": len(u.headers), "truncated": u.truncated, "created_at": u.created_at.isoformat()}
        if preview:
            d["headers"] = u.headers
            d["preview"] = (u.rows or [])[:50]
        return d

    def list(self) -> list[dict]:
        rows = self.db.scalars(select(AnalystUpload).where(AnalystUpload.organisation_id == self.ctx.organisation_id,
                                                           AnalystUpload.deleted_at.is_(None))
                               .order_by(AnalystUpload.created_at.desc())).all()
        return [self.out(u) for u in rows]

    def get(self, upload_id: uuid.UUID) -> dict:
        return self.out(self._get(upload_id), preview=True)

    def delete(self, upload_id: uuid.UUID) -> None:
        """Removed from the list and from new analyses; earlier analyses keep the facts they used."""
        u = self._get(upload_id)
        u.deleted_at = datetime.now(UTC)
        AuditService(self.db).record("financial_analyst.file_removed", actor=self.ctx.actor,
                                     organisation_id=self.ctx.organisation_id, entity_type="analyst_upload",
                                     entity_id=u.id, details={"file_name": u.file_name})
        self.db.commit()
