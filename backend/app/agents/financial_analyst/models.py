"""Financial Analyst tables (prefix analyst_).

- `analyst_settings`: one row per organisation: on/off, model and the organisation's Anthropic API key,
  encrypted (Fernet, key derived from SECRET_KEY). The key never leaves the backend.
- `analyst_uploads`: supporting files uploaded to the analyst (stored in platform storage; the extracted
  rows are kept for Claude to read).
- `analyst_runs`: every analysis: the request, the instructions and skills used (with SHA-256), the facts
  sent, the data snapshot fingerprint, the execution stages, Claude's structured result, the integrity checks,
  usage and errors. A finished run cannot be changed (database trigger); a re-run creates a new row.
- `analyst_schedules`: recurring or one-off analyses run by the platform scheduler.
- `analyst_content_versions`: an organisation's edits of the instructions and skills, versioned and append-only.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, OrgOwned, Timestamps, UUIDPk

FINISHED = ("completed", "completed_with_issues", "failed", "skipped")


def _fk(table: str, ondelete: str = "SET NULL", nullable: bool = True):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


class AnalystSettings(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "analyst_settings"
    __table_args__ = (UniqueConstraint("organisation_id"),)

    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    model: Mapped[str | None] = mapped_column(String(100))
    api_key_encrypted: Mapped[str | None] = mapped_column(Text)
    api_key_hint: Mapped[str | None] = mapped_column(String(12))        # last 4 characters, for recognition
    api_key_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    api_key_set_by: Mapped[uuid.UUID | None] = _fk("users")
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_test_message: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = _fk("users")


class AnalystUpload(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "analyst_uploads"
    __table_args__ = (Index("ix_analyst_uploads_org_created", "organisation_id", "created_at"),)

    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(String(300))
    file_format: Mapped[str] = mapped_column(String(10), nullable=False)        # csv | xlsx
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    sheet_name: Mapped[str | None] = mapped_column(String(100))
    headers: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    rows: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)     # extracted text values
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = _fk("users")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AnalystSchedule(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "analyst_schedules"
    __table_args__ = (Index("ix_analyst_schedules_due", "enabled", "next_run_at"),)

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    request: Mapped[str] = mapped_column(Text, nullable=False)
    quick_action: Mapped[str | None] = mapped_column(String(40))
    parameters: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    frequency: Mapped[str] = mapped_column(String(10), nullable=False)          # once|daily|weekly|monthly
    time_of_day: Mapped[str] = mapped_column(String(5), nullable=False)        # HH:MM, organisation time zone
    weekday: Mapped[int | None] = mapped_column(Integer)                       # 0 = Monday (weekly)
    day_of_month: Mapped[int | None] = mapped_column(Integer)                  # 1-28, or 0 = last day (monthly)
    run_on: Mapped[str | None] = mapped_column(String(10))                     # YYYY-MM-DD (once)
    period_rule: Mapped[str] = mapped_column(String(20), nullable=False, default="latest")
    on_unchanged: Mapped[str] = mapped_column(String(20), nullable=False, default="skip")  # skip|monitoring_update
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retry_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # occurrence being retried
    retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(30))
    last_message: Mapped[str | None] = mapped_column(Text)
    last_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_fingerprint: Mapped[str | None] = mapped_column(String(64))
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    run_as_user_id: Mapped[uuid.UUID | None] = _fk("users")
    created_by: Mapped[uuid.UUID | None] = _fk("users")
    updated_by: Mapped[uuid.UUID | None] = _fk("users")


class AnalystRun(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "analyst_runs"
    __table_args__ = (
        UniqueConstraint("organisation_id", "run_number"),
        Index("ix_analyst_runs_org_created", "organisation_id", "created_at"),
        # One run per schedule occurrence and attempt: two scheduler processes can never both run it.
        Index("uq_analyst_runs_occurrence", "schedule_id", "scheduled_for", "attempt", unique=True,
              postgresql_where=text("schedule_id IS NOT NULL")),
    )

    run_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    request: Mapped[str] = mapped_column(Text, nullable=False)
    quick_action: Mapped[str | None] = mapped_column(String(40))
    parameters: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    trigger: Mapped[str] = mapped_column(String(20), nullable=False)            # manual|scheduled|rerun|monitoring
    schedule_id: Mapped[uuid.UUID | None] = _fk("analyst_schedules")
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_run_id: Mapped[uuid.UUID | None] = _fk("analyst_runs")
    operation_run_id: Mapped[uuid.UUID | None] = _fk("operation_runs")
    status: Mapped[str] = mapped_column(String(30), nullable=False)    # queued|running|completed|completed_with_issues|failed|skipped
    message: Mapped[str | None] = mapped_column(Text)
    stages: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    instructions_sha256: Mapped[str | None] = mapped_column(String(64))
    skills: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)        # [{name, title, sha256}]
    data_used: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)     # datasets, portfolios, uploads
    data_fingerprint: Mapped[str | None] = mapped_column(String(64))
    facts: Mapped[dict | None] = mapped_column(JSONB)                                 # exactly what Claude was given
    tool_calls: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)     # [{name, input, rows}]
    result: Mapped[dict | None] = mapped_column(JSONB)
    checks: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    revised: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    model: Mapped[str | None] = mapped_column(String(100))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = _fk("users")


class AnalystContentVersion(UUIDPk, Timestamps, OrgOwned, Base):
    """An organisation's edit of the instructions or of a skill (append-only; D-120).

    key: "instructions" or "skills/<name>". content NULL means "use the built-in file" (a reset) or, for a skill the
    organisation created, "removed". The latest version per key is the one in use.
    """

    __tablename__ = "analyst_content_versions"
    __table_args__ = (UniqueConstraint("organisation_id", "key", "version"),
                      Index("ix_analyst_content_org_key", "organisation_id", "key", "version"))

    key: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(20), nullable=False)      # edit | restore | reset | create | delete
    note: Mapped[str] = mapped_column(String(300), nullable=False)
    created_by: Mapped[uuid.UUID | None] = _fk("users")
