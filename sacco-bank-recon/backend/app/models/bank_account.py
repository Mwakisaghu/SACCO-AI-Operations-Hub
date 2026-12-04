import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Index, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, OrgOwned, SoftDelete, Timestamps, UUIDPk

# Money columns: NUMERIC(20, 2) maps to Python Decimal. No floats anywhere.
MONEY = Numeric(20, 2)


class CashbookAccount(UUIDPk, Timestamps, SoftDelete, OrgOwned, Base):
    """A GL bank account in the SACCO's accounting system (e.g. Business Central G/L 20100)."""

    __tablename__ = "cashbook_accounts"
    __table_args__ = (
        Index("uq_cashbook_accounts_org_gl", "organisation_id", "gl_account_no", unique=True,
              postgresql_where=text("deleted_at IS NULL")),
    )

    gl_account_no: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    source_system: Mapped[str | None] = mapped_column(String(100))


class BankAccount(UUIDPk, Timestamps, SoftDelete, OrgOwned, Base):
    __tablename__ = "bank_accounts"
    __table_args__ = (
        Index("uq_bank_accounts_org_bank_acct", "organisation_id", "bank_name", "account_number", unique=True,
              postgresql_where=text("deleted_at IS NULL")),
    )

    bank_name: Mapped[str] = mapped_column(String(100), nullable=False)
    bank_code: Mapped[str | None] = mapped_column(String(20))  # e.g. NCBA, KCB, COOP, EQUITY, OTHER
    branch: Mapped[str | None] = mapped_column(String(100))
    account_name: Mapped[str] = mapped_column(String(200), nullable=False)
    account_number: Mapped[str] = mapped_column(String(50), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    cashbook_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cashbook_accounts.id", ondelete="RESTRICT")
    )
    description: Mapped[str | None] = mapped_column(Text)
    opening_balance: Mapped[Decimal] = mapped_column(MONEY, nullable=False, default=Decimal("0.00"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")  # active | inactive | closed

    cashbook_account: Mapped[CashbookAccount | None] = relationship(lazy="joined")
