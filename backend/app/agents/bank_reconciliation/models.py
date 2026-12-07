import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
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


# --- Phase 4: reconciliations, runs, matches, exceptions ---------------------------------------------------
# A reconciliation is one bank account + period. Each execution of the matching engine is a
# reconciliation_run linked to a platform operation_run. Runs are never overwritten: a new run gets
# the next run_number and becomes is_current; earlier runs remain readable as history. Reviewer
# actions (confirm/reject/reverse/manual match, exception edits) are allowed on the current run only.

class Reconciliation(UUIDPk, Timestamps, SoftDelete, OrgOwned, Base):
    __tablename__ = "reconciliations"
    __table_args__ = (
        Index("uq_reconciliations_account_period", "bank_account_id", "period_start", "period_end",
              unique=True, postgresql_where=text("deleted_at IS NULL")),
        CheckConstraint("period_end >= period_start", name="period_order"),
    )

    bank_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")  # draft|in_progress|completed
    previous_reconciliation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliations.id", ondelete="RESTRICT"))
    current_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliation_runs.id", ondelete="SET NULL", use_alter=True))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ReconciliationRun(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "reconciliation_runs"
    __table_args__ = (
        UniqueConstraint("reconciliation_id", "run_number"),
        Index("uq_reconciliation_runs_current", "reconciliation_id", unique=True, postgresql_where=text("is_current")),
    )

    reconciliation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliations.id", ondelete="RESTRICT"), nullable=False, index=True)
    operation_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("operation_runs.id", ondelete="RESTRICT"), nullable=False, unique=True)
    run_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")  # mirrors the operation run
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)        # matching/classification settings snapshot
    scope: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # transaction ids considered
    stats: Mapped[dict | None] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ReconciliationMatch(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "reconciliation_matches"
    __table_args__ = (Index("ix_recon_matches_run_status", "run_id", "review_status"),)

    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliation_runs.id", ondelete="RESTRICT"), nullable=False)
    reconciliation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliations.id", ondelete="RESTRICT"), nullable=False, index=True)
    rule: Mapped[str] = mapped_column(String(50), nullable=False)
    match_type: Mapped[str] = mapped_column(String(20), nullable=False)       # exact|suggested|group|manual
    review_status: Mapped[str] = mapped_column(String(20), nullable=False)    # auto|pending|confirmed|rejected|reversed
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    amount_difference: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    date_difference_days: Mapped[int] = mapped_column(Integer, nullable=False)
    bank_total: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    book_total: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    reference_comparison: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    description_comparison: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    carried_from_match_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliation_matches.id", ondelete="RESTRICT"))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_reason: Mapped[str | None] = mapped_column(Text)


class MatchItem(UUIDPk, Timestamps, OrgOwned, Base):
    """One transaction inside a match. Active items enforce the one-allocation rule per run."""

    __tablename__ = "match_items"
    __table_args__ = (
        CheckConstraint("(bank_transaction_id IS NULL) <> (cashbook_transaction_id IS NULL)", name="one_txn"),
        Index("uq_match_items_active_bank", "run_id", "bank_transaction_id", unique=True,
              postgresql_where=text("active AND bank_transaction_id IS NOT NULL")),
        Index("uq_match_items_active_book", "run_id", "cashbook_transaction_id", unique=True,
              postgresql_where=text("active AND cashbook_transaction_id IS NOT NULL")),
    )

    match_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliation_matches.id", ondelete="RESTRICT"), nullable=False, index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliation_runs.id", ondelete="RESTRICT"), nullable=False)
    side: Mapped[str] = mapped_column(String(4), nullable=False)  # bank|book
    bank_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_transactions.id", ondelete="RESTRICT"))
    cashbook_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cashbook_transactions.id", ondelete="RESTRICT"))
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class MatchEvidence(UUIDPk, Timestamps, OrgOwned, Base):
    """Why a match exists or changed: the engine's evidence, then every reviewer action."""

    __tablename__ = "match_evidence"

    match_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliation_matches.id", ondelete="RESTRICT"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)  # engine|confirmed|rejected|reversed|manual|carried
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ReconciliationException(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "exceptions"
    __table_args__ = (
        CheckConstraint("(bank_transaction_id IS NULL) <> (cashbook_transaction_id IS NULL)", name="one_txn"),
        Index("ix_exceptions_run_class", "run_id", "classification", "status"),
        Index("uq_exceptions_run_bank", "run_id", "bank_transaction_id", unique=True,
              postgresql_where=text("bank_transaction_id IS NOT NULL")),
        Index("uq_exceptions_run_book", "run_id", "cashbook_transaction_id", unique=True,
              postgresql_where=text("cashbook_transaction_id IS NOT NULL")),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliation_runs.id", ondelete="RESTRICT"), nullable=False)
    reconciliation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliations.id", ondelete="RESTRICT"), nullable=False, index=True)
    side: Mapped[str] = mapped_column(String(4), nullable=False)
    bank_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_transactions.id", ondelete="RESTRICT"))
    cashbook_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cashbook_transactions.id", ondelete="RESTRICT"))
    txn_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)          # signed: + into bank
    reference: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    classification: Mapped[str] = mapped_column(String(40), nullable=False)
    system_classification: Mapped[str] = mapped_column(String(40), nullable=False)
    rule: Mapped[str] = mapped_column(String(60), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    related_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    prior_period: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    long_outstanding: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    age_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")  # open|resolved|cleared
    manually_classified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    classification_reason: Mapped[str | None] = mapped_column(Text)
    resolution_reason: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    carried_from_exception_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("exceptions.id", ondelete="RESTRICT"))


class InvestigationNote(UUIDPk, Timestamps, OrgOwned, Base):
    """Notes attach to a transaction within a reconciliation, so they survive re-runs."""

    __tablename__ = "investigation_notes"
    __table_args__ = (
        CheckConstraint("(bank_transaction_id IS NULL) <> (cashbook_transaction_id IS NULL)", name="one_txn"),
    )

    reconciliation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliations.id", ondelete="RESTRICT"), nullable=False, index=True)
    exception_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("exceptions.id", ondelete="SET NULL"))
    bank_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_transactions.id", ondelete="RESTRICT"), index=True)
    cashbook_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cashbook_transactions.id", ondelete="RESTRICT"), index=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


# --- Phase 5: adjustments, supporting documents, completion -------------------------------------------
# Adjustments belong to the reconciliation (not to one run). System adjustments are proposed from the
# current run's exceptions and kept in step with them; manual ones are recorded by people with
# evidence. A transaction can back at most one active (proposed/accepted) adjustment.

class Adjustment(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "adjustments"
    __table_args__ = (
        CheckConstraint("NOT (bank_transaction_id IS NOT NULL AND cashbook_transaction_id IS NOT NULL)",
                        name="at_most_one_txn"),
        CheckConstraint("source IN ('system', 'manual')", name="source_valid"),
        CheckConstraint("status IN ('proposed', 'accepted', 'rejected', 'void')", name="status_valid"),
        Index("uq_adjustments_active_bank", "reconciliation_id", "bank_transaction_id", unique=True,
              postgresql_where=text("status IN ('proposed', 'accepted') AND bank_transaction_id IS NOT NULL")),
        Index("uq_adjustments_active_book", "reconciliation_id", "cashbook_transaction_id", unique=True,
              postgresql_where=text("status IN ('proposed', 'accepted') AND cashbook_transaction_id IS NOT NULL")),
        Index("ix_adjustments_rec_status", "reconciliation_id", "status"),
    )

    reconciliation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliations.id", ondelete="RESTRICT"), nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    component: Mapped[str] = mapped_column(String(40), nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)     # signed effect on the adjusted balance
    description: Mapped[str] = mapped_column(Text, nullable=False)
    rule: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    bank_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_transactions.id", ondelete="RESTRICT"))
    cashbook_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cashbook_transactions.id", ondelete="RESTRICT"))
    exception_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("exceptions.id", ondelete="SET NULL"))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class SupportingDocument(UUIDPk, Timestamps, SoftDelete, OrgOwned, Base):
    """Evidence attached to a transaction's exception, to an adjustment, or to the reconciliation."""

    __tablename__ = "supporting_documents"
    __table_args__ = (
        CheckConstraint("NOT (bank_transaction_id IS NOT NULL AND cashbook_transaction_id IS NOT NULL)",
                        name="at_most_one_txn"),
        Index("ix_supporting_documents_rec", "reconciliation_id"),
    )

    reconciliation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliations.id", ondelete="RESTRICT"), nullable=False)
    bank_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bank_transactions.id", ondelete="RESTRICT"))
    cashbook_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cashbook_transactions.id", ondelete="RESTRICT"))
    adjustment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("adjustments.id", ondelete="RESTRICT"))
    file_name: Mapped[str] = mapped_column(String(200), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    removed_reason: Mapped[str | None] = mapped_column(Text)


class ReconciliationCompletion(UUIDPk, Timestamps, OrgOwned, Base):
    """Each 'mark complete' and 'reopen', with the calculation exactly as it stood (no approval stage, D-058)."""

    __tablename__ = "reconciliation_completions"
    __table_args__ = (CheckConstraint("action IN ('completed', 'reopened')", name="action_valid"),)

    reconciliation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliations.id", ondelete="RESTRICT"), nullable=False, index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliation_runs.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(String(12), nullable=False)
    calculation: Mapped[dict] = mapped_column(JSONB, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
