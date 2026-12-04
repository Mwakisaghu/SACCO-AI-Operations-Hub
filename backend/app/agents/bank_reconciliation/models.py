import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, UniqueConstraint, ForeignKey, Index, Integer, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, OrgOwned, SoftDelete, Timestamps, UUIDPk
from app.platform.models import ImportBatch, ImportRow, UploadedFile  # noqa: F401  (FK targets)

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
    # Other codes that identify this account in exports, e.g. the Business Central *bank account* code
    # (Bank Account Ledger Entries show the bank account card code, not the G/L account number).
    external_codes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")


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


# --- Imported statements and transactions (Phase 2) ---------------------------------------------
# Direction convention for signed_amount, used by both tables so they compare directly:
#   positive = money INTO the bank account, negative = money OUT.
#   Bank statement:  signed_amount = credit - debit   (bank credit = deposit)
#   Cashbook (GL):   signed_amount = debit - credit   (GL debit = increase in the bank asset)
# So a KES 50,000 deposit is +50,000.00 on both sides.


class BankStatement(UUIDPk, Timestamps, OrgOwned, Base):
    """One accepted bank statement import for a bank account and period."""

    __tablename__ = "bank_statements"
    __table_args__ = (Index("ix_bank_statements_account_period", "bank_account_id", "period_end"),)

    bank_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="RESTRICT"), nullable=False)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_batches.id", ondelete="RESTRICT"), nullable=False, unique=True)
    source_file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("uploaded_files.id", ondelete="RESTRICT"), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    opening_balance: Mapped[Decimal | None] = mapped_column(MONEY)
    closing_balance: Mapped[Decimal | None] = mapped_column(MONEY)
    total_debits: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    total_credits: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    transaction_count: Mapped[int] = mapped_column(Integer, nullable=False)
    source_format: Mapped[str | None] = mapped_column(String(20))
    bank_profile_code: Mapped[str | None] = mapped_column(String(50))
    bank_profile_version: Mapped[int | None] = mapped_column(Integer)
    statement_reference: Mapped[str | None] = mapped_column(String(100))


class CashbookExtract(UUIDPk, Timestamps, OrgOwned, Base):
    """One accepted cashbook (bank GL) import for a bank account and period."""

    __tablename__ = "cashbook_extracts"
    __table_args__ = (Index("ix_cashbook_extracts_account_period", "bank_account_id", "period_end"),)

    bank_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="RESTRICT"), nullable=False)
    cashbook_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cashbook_accounts.id", ondelete="RESTRICT"))
    import_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_batches.id", ondelete="RESTRICT"), nullable=False, unique=True)
    source_file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("uploaded_files.id", ondelete="RESTRICT"), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    opening_balance: Mapped[Decimal | None] = mapped_column(MONEY)
    closing_balance: Mapped[Decimal | None] = mapped_column(MONEY)
    total_debits: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    total_credits: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    transaction_count: Mapped[int] = mapped_column(Integer, nullable=False)


class _TxnCommon:
    """Columns of the standard transaction model shared by bank and cashbook transactions."""

    source_file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("uploaded_files.id", ondelete="RESTRICT"), nullable=False)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_batches.id", ondelete="RESTRICT"), nullable=False, index=True)
    import_row_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_rows.id", ondelete="RESTRICT"), nullable=False, unique=True)
    source_row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    debit: Mapped[Decimal] = mapped_column(MONEY, nullable=False)    # as shown in the source document
    credit: Mapped[Decimal] = mapped_column(MONEY, nullable=False)   # as shown in the source document
    signed_amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)  # + into bank, - out of bank
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    original_values: Mapped[dict] = mapped_column(JSONB, nullable=False)
    normalised_values: Mapped[dict] = mapped_column(JSONB, nullable=False)
    validation_status: Mapped[str] = mapped_column(String(10), nullable=False)  # valid | warning
    match_status: Mapped[str] = mapped_column(String(20), nullable=False, default="unmatched")  # used from Phase 4


class BankTransaction(UUIDPk, Timestamps, OrgOwned, _TxnCommon, Base):
    __tablename__ = "bank_transactions"
    __table_args__ = (
        Index("ix_bank_txn_account_date", "bank_account_id", "transaction_date"),
        Index("ix_bank_txn_account_amount", "bank_account_id", "signed_amount"),
        CheckConstraint("debit >= 0 AND credit >= 0 AND (debit = 0 OR credit = 0)", name="one_side"),
    )

    bank_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="RESTRICT"), nullable=False)
    statement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_statements.id", ondelete="RESTRICT"), nullable=False, index=True)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    value_date: Mapped[date | None] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(200))
    running_balance: Mapped[Decimal | None] = mapped_column(MONEY)


class CashbookTransaction(UUIDPk, Timestamps, OrgOwned, _TxnCommon, Base):
    __tablename__ = "cashbook_transactions"
    __table_args__ = (
        Index("ix_cb_txn_account_date", "bank_account_id", "posting_date"),
        Index("ix_cb_txn_account_amount", "bank_account_id", "signed_amount"),
        CheckConstraint("debit >= 0 AND credit >= 0 AND (debit = 0 OR credit = 0)", name="one_side"),
    )

    bank_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="RESTRICT"), nullable=False)
    extract_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cashbook_extracts.id", ondelete="RESTRICT"), nullable=False, index=True)
    posting_date: Mapped[date] = mapped_column(Date, nullable=False)
    document_no: Mapped[str | None] = mapped_column(String(100))
    external_document_no: Mapped[str | None] = mapped_column(String(100))
    account_no: Mapped[str | None] = mapped_column(String(50))
    source_system: Mapped[str | None] = mapped_column(String(100))
    branch_code: Mapped[str | None] = mapped_column(String(50))


class BankProfile(UUIDPk, Timestamps, Base):
    """Versioned bank import profile (system-defined; synced from bank_profiles.py on deployment)."""

    __tablename__ = "bank_profiles"
    __table_args__ = (UniqueConstraint("code", "version"),)

    code: Mapped[str] = mapped_column(String(50), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    bank_code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    validation_status: Mapped[str] = mapped_column(String(20), nullable=False)  # unverified | verified | generic
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    definition: Mapped[dict] = mapped_column(JSONB, nullable=False)
