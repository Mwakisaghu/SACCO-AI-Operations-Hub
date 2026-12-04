import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDelete, Timestamps, UUIDPk


class Organisation(UUIDPk, Timestamps, SoftDelete, Base):
    __tablename__ = "organisations"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)  # organisation identifier
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="KES")
    time_zone: Mapped[str] = mapped_column(String(64), nullable=False, default="Africa/Nairobi")
    contact_email: Mapped[str | None] = mapped_column(String(254))
    contact_phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    # Reporting configuration: e.g. report footer, preparer/reviewer titles, amount precision.
    reporting_config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_sample_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class SystemSetting(UUIDPk, Timestamps, Base):
    """Key/value settings. organisation_id NULL = global default; set = per-tenant override."""

    __tablename__ = "system_settings"
    __table_args__ = (UniqueConstraint("organisation_id", "key"),)

    organisation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), index=True
    )
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
