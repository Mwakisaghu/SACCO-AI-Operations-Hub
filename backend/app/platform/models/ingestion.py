"""Shared ingestion tables: uploaded files, mapping profiles, import batches and rows.

Agents own their *business* tables (e.g. bank_transactions); the platform owns
the path from an uploaded file to validated, normalised rows. Every source row
is kept in import_rows, including rejected and skipped rows with their reasons.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, OrgOwned, SoftDelete, Timestamps, UUIDPk


class OrganisationAgent(UUIDPk, Timestamps, OrgOwned, Base):
    """Which agents an organisation has enabled (SaaS packaging / self-hosted scoping)."""

    __tablename__ = "organisation_agents"
    __table_args__ = (UniqueConstraint("organisation_id", "agent_code"),)

    agent_code: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class UploadedFile(UUIDPk, Timestamps, SoftDelete, OrgOwned, Base):
    __tablename__ = "uploaded_files"
    __table_args__ = (Index("ix_uploaded_files_org_sha", "organisation_id", "sha256"),)

    agent_code: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(String(100), nullable=False)  # target schema code
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    declared_content_type: Mapped[str | None] = mapped_column(String(150))
    detected_format: Mapped[str] = mapped_column(String(20), nullable=False)  # csv | xlsx | xls | txt
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the stored file was deleted after the retention period (D-097). The row, its import
    # rows and the transactions created from it are kept.
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImportProfile(UUIDPk, Timestamps, OrgOwned, Base):
    """A versioned, reusable column mapping. Editing creates a new version; old versions are kept
    because import batches reference the exact version they used."""

    __tablename__ = "import_profiles"
    __table_args__ = (
        UniqueConstraint("organisation_id", "profile_key", "version"),
        Index("uq_import_profiles_current", "organisation_id", "profile_key", unique=True,
              postgresql_where=text("is_current")),
        Index("ix_import_profiles_lookup", "organisation_id", "target_schema", "header_fingerprint"),
    )

    profile_key: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, default=uuid.uuid4)
    target_schema: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    retired: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    header_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    sample_headers: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)
    change_note: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ImportBatch(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "import_batches"
    __table_args__ = (Index("ix_import_batches_org_schema_status", "organisation_id", "target_schema", "status"),)

    agent_code: Mapped[str] = mapped_column(String(64), nullable=False)
    target_schema: Mapped[str] = mapped_column(String(100), nullable=False)
    uploaded_file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("uploaded_files.id", ondelete="RESTRICT"), nullable=False)
    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_profiles.id", ondelete="SET NULL"))
    # uploaded -> needs_mapping -> validated -> accepted | discarded
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="uploaded")
    context: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)      # agent context (account, period...)
    mapping: Mapped[dict | None] = mapped_column(JSONB)                               # config snapshot actually applied
    table_meta: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)   # sheet, header row, headers, preamble
    report: Mapped[dict | None] = mapped_column(JSONB)                                # validation report
    summary: Mapped[dict | None] = mapped_column(JSONB)                               # counts and totals
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discarded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discard_reason: Mapped[str | None] = mapped_column(Text)


class ImportRow(UUIDPk, OrgOwned, Base):
    """One source row. Raw values are exactly what the file contained (as text)."""

    __tablename__ = "import_rows"
    __table_args__ = (
        UniqueConstraint("batch_id", "row_number"),
        Index("ix_import_rows_batch_status", "batch_id", "status"),
    )

    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=False)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-based row number in the source sheet
    status: Mapped[str] = mapped_column(String(10), nullable=False)    # valid | warning | rejected | skipped
    raw: Mapped[dict] = mapped_column(JSONB, nullable=False)
    normalised: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    issues: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
