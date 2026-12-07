"""AI analyses: every request to an AI provider and its answer, kept for audit.

AI output lives only here. It is never copied into transactions, matches, exceptions or
balances (D-065).
"""

import uuid

from sqlalchemy import ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, OrgOwned, Timestamps, UUIDPk


class AIAnalysis(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "ai_analyses"
    __table_args__ = (
        Index("ix_ai_analyses_subject", "organisation_id", "subject_type", "subject_id"),
        Index("ix_ai_analyses_thread", "organisation_id", "thread_id"),
        Index("ix_ai_analyses_org_created", "organisation_id", "created_at"),
    )

    agent_code: Mapped[str] = mapped_column(String(64), nullable=False)
    task_code: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # completed|failed|unavailable
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str | None] = mapped_column(String(100))
    context: Mapped[dict] = mapped_column(JSONB, nullable=False)       # exactly what was sent
    context_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    output: Mapped[dict | None] = mapped_column(JSONB)                 # validated structured answer
    warnings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    # Questions (D-082): the user's question and the conversation it belongs to.
    question: Mapped[str | None] = mapped_column(Text)
    thread_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # SHA-256 of the subject's data before any question was added: tells whether the subject has
    # changed since the answer was written (D-084).
    subject_fingerprint: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
