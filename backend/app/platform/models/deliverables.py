"""Generated deliverables (reports, workbooks, import files). Each row is immutable once written (D-088).

A new generation always creates a new row and a new stored file, so a report given to an auditor
can always be downloaded again exactly as it was, with its checksum.
"""

import uuid

from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, OrgOwned, Timestamps, UUIDPk


class GeneratedReport(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "generated_reports"
    __table_args__ = (
        Index("ix_generated_reports_subject", "organisation_id", "subject_type", "subject_id"),
        Index("ix_generated_reports_org_created", "organisation_id", "created_at"),
    )

    agent_code: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)        # e.g. reconciliation_workbook
    file_name: Mapped[str] = mapped_column(String(200), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    parameters: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)   # options used
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)      # counts, warnings, ids
    # Fingerprint of the subject's data when generated: tells whether the report is out of date.
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
