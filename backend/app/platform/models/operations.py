"""Operation runs: one execution of an agent operation (e.g. a reconciliation matching run).

A run moves queued -> running -> completed | failed. Once completed or failed the row is
immutable (enforced by a database trigger), so historical results can never be
overwritten; a new execution is a new run.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, OrgOwned, Timestamps, UUIDPk


class OperationRun(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "operation_runs"
    __table_args__ = (Index("ix_operation_runs_queue", "status", "created_at"),)

    agent_code: Mapped[str] = mapped_column(String(64), nullable=False)
    run_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    progress_message: Mapped[str | None] = mapped_column(String(300))
    config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)    # configuration snapshot
    inputs: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    summary: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    worker: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
