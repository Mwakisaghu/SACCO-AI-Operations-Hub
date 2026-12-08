"""Financial Analyst tables (prefix fa_), part of the Financial Reporting agent.

- `fa_settings`: the organisation's indicator (KPI) definitions and the forecast that monitoring watches.
- `fa_schedules`: when monitoring runs (daily, weekly or monthly), and as whom.
- `fa_analyses`: every monitoring analysis, immutable (database trigger). A check that finds no new data is
  recorded as `no_new_data` and creates no observations, so a repeated analysis never invents movements.
- `fa_observations`: observations tracked across analyses: first seen, last seen, resolved.
- `fa_forecasts`: integrated three-statement forecasts with their saved assumptions and scenarios, immutable
  (database trigger); changing an assumption creates a new version.
- `fa_commentary`: editable management commentary for an analysis, labelled by origin (person or AI).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, OrgOwned, Timestamps, UUIDPk


def _fk(table: str, ondelete: str = "RESTRICT", nullable: bool = True):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


class FaSettings(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "fa_settings"
    __table_args__ = (UniqueConstraint("organisation_id"),)

    kpis: Mapped[list | None] = mapped_column(JSONB)                  # None: the built-in definitions
    monitoring_forecast_id: Mapped[uuid.UUID | None] = _fk("fa_forecasts", "SET NULL")
    updated_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL")


class FaSchedule(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "fa_schedules"
    __table_args__ = (UniqueConstraint("organisation_id"), Index("ix_fa_schedules_due", "enabled", "next_run_at"))

    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    frequency: Mapped[str] = mapped_column(String(10), nullable=False, default="weekly")   # daily|weekly|monthly
    time_of_day: Mapped[str] = mapped_column(String(5), nullable=False, default="07:00")   # HH:MM, organisation time
    weekday: Mapped[int] = mapped_column(Integer, nullable=False, default=0)               # 0 = Monday
    day_of_month: Mapped[int] = mapped_column(Integer, nullable=False, default=1)          # 1..28
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    run_as_user_id: Mapped[uuid.UUID | None] = _fk("users", "SET NULL")
    updated_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL")


class FaAnalysis(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "fa_analyses"
    __table_args__ = (UniqueConstraint("organisation_id", "analysis_number"),
                      Index("ix_fa_analyses_org_created", "organisation_id", "created_at"))

    analysis_number: Mapped[int] = mapped_column(Integer, nullable=False)
    trigger: Mapped[str] = mapped_column(String(12), nullable=False)      # manual|scheduled|new_data|cli
    status: Mapped[str] = mapped_column(String(15), nullable=False)       # completed|no_new_data|not_possible
    message: Mapped[str] = mapped_column(Text, nullable=False)
    run_id: Mapped[uuid.UUID | None] = _fk("fr_runs")
    previous_analysis_id: Mapped[uuid.UUID | None] = _fk("fa_analyses")
    data_fingerprint: Mapped[str | None] = mapped_column(String(64))
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    results: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    operation_run_id: Mapped[uuid.UUID | None] = _fk("operation_runs", "SET NULL")
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL")


class FaObservation(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "fa_observations"
    __table_args__ = (
        Index("uq_fa_observations_open", "organisation_id", "key", unique=True,
              postgresql_where=text("status = 'open'")),
        Index("ix_fa_observations_org_status", "organisation_id", "status"),
    )

    key: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)       # open | resolved
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)    # risk | positive | info
    severity: Mapped[str] = mapped_column(String(6), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    first_analysis_id: Mapped[uuid.UUID] = _fk("fa_analyses", nullable=False)
    last_analysis_id: Mapped[uuid.UUID] = _fk("fa_analyses", nullable=False)
    resolved_analysis_id: Mapped[uuid.UUID | None] = _fk("fa_analyses")
    occurrences: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    history: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)


class FaForecast(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "fa_forecasts"
    __table_args__ = (UniqueConstraint("organisation_id", "forecast_number", "version"),
                      Index("ix_fa_forecasts_org", "organisation_id", "created_at"))

    forecast_number: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_id: Mapped[uuid.UUID | None] = _fk("fa_forecasts")
    base_run_id: Mapped[uuid.UUID] = _fk("fr_runs", nullable=False)
    frequency: Mapped[str] = mapped_column(String(10), nullable=False)
    periods: Mapped[int] = mapped_column(Integer, nullable=False)
    basis: Mapped[str] = mapped_column(String(10), nullable=False)        # actual | budget
    base_assumptions: Mapped[list] = mapped_column(JSONB, nullable=False)
    scenarios: Mapped[list] = mapped_column(JSONB, nullable=False)        # definitions + resolved assumptions
    results: Mapped[dict] = mapped_column(JSONB, nullable=False)          # scenario code -> projection
    limitations: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    input_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL")


class FaCommentary(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "fa_commentary"
    __table_args__ = (UniqueConstraint("analysis_id", "section"),)

    analysis_id: Mapped[uuid.UUID] = _fk("fa_analyses", "CASCADE", nullable=False)
    section: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    origin: Mapped[str] = mapped_column(String(10), nullable=False)      # user | ai | ai_edited
    ai_analysis_id: Mapped[uuid.UUID | None] = _fk("ai_analyses", "SET NULL")
    updated_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL")
