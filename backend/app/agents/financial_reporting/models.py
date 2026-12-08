"""Financial Reporting tables (prefix fr_).

Accepted imports become *datasets* that never change: a trial balance or a G/L entry export for one
period (`fr_datasets` with per-account `fr_balances`, and `fr_gl_entries` for G/L exports), a fixed
asset register (`fr_asset_registers`/`fr_fixed_assets`) and a loan portfolio
(`fr_loan_portfolios`/`fr_loans`). Every balance, entry, asset and loan keeps the import row it came
from, so each reported figure traces back to a row of an uploaded file.

The chart of accounts (`fr_accounts`) and account mappings (`fr_account_mappings`) are the
organisation's configuration. The reporting template is versioned (`fr_templates`).

A reporting run (`fr_runs`) stores its inputs, a snapshot of the template and mappings it used and
its complete results. Runs are immutable (database trigger): a new run is created instead. The
validation exceptions of a run (`fr_exceptions`) carry review notes, and management commentary
(`fr_commentary`) is editable text about a run. Monetary amounts are NUMERIC(20,2), handled as
Decimal; balances are signed debit-positive.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, OrgOwned, Timestamps, UUIDPk

Money = Numeric(20, 2)


def _fk(table: str, ondelete: str = "RESTRICT", nullable: bool = False):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


class _Dimensions:
    branch: Mapped[str | None] = mapped_column(String(50))
    department: Mapped[str | None] = mapped_column(String(50))
    cost_centre: Mapped[str | None] = mapped_column(String(50))
    dimension_1: Mapped[str | None] = mapped_column(String(50))
    dimension_2: Mapped[str | None] = mapped_column(String(50))


class _Source:
    import_row_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_rows.id", ondelete="SET NULL"))
    source_row_number: Mapped[int | None] = mapped_column(Integer)


class FrAccount(UUIDPk, Timestamps, OrgOwned, Base):
    """The organisation's chart of accounts, as last imported (each import updates it, audited)."""

    __tablename__ = "fr_accounts"
    __table_args__ = (UniqueConstraint("organisation_id", "account_no"),)

    account_no: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False, default="posting")
    nature: Mapped[str | None] = mapped_column(String(12))            # asset|liability|equity|income|expense
    income_balance: Mapped[str | None] = mapped_column(String(20))    # balance_sheet|income_statement
    category: Mapped[str | None] = mapped_column(String(100))
    subcategory: Mapped[str | None] = mapped_column(String(150))
    blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_batch_id: Mapped[uuid.UUID | None] = _fk("import_batches", "SET NULL", nullable=True)
    source_row_number: Mapped[int | None] = mapped_column(Integer)


class FrDataset(UUIDPk, Timestamps, OrgOwned, Base):
    """Account balances for one period from one accepted import: actual figures or a budget."""

    __tablename__ = "fr_datasets"
    __table_args__ = (Index("ix_fr_datasets_org_period", "organisation_id", "kind", "period_end"),)

    kind: Mapped[str] = mapped_column(String(10), nullable=False)          # actual | budget
    source: Mapped[str] = mapped_column(String(20), nullable=False)        # trial_balance | gl_entries
    label: Mapped[str] = mapped_column(String(150), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_batches.id", ondelete="RESTRICT"), nullable=False, unique=True)
    source_file_id: Mapped[uuid.UUID] = _fk("uploaded_files")
    has_opening: Mapped[bool] = mapped_column(Boolean, nullable=False)
    has_movements: Mapped[bool] = mapped_column(Boolean, nullable=False)
    has_closing: Mapped[bool] = mapped_column(Boolean, nullable=False)
    dimensions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)   # dimension fields present
    includes_history: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    opening_dataset_id: Mapped[uuid.UUID | None] = _fk("fr_datasets", "RESTRICT", nullable=True)
    totals: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    account_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    entry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)


class FrBalance(UUIDPk, _Dimensions, _Source, OrgOwned, Base):
    """One account (and dimension combination) in a dataset. Signed debit-positive.
    opening/closing are NULL when the source did not provide (and they cannot be derived)."""

    __tablename__ = "fr_balances"
    __table_args__ = (Index("ix_fr_balances_dataset_account", "dataset_id", "account_no"),)

    dataset_id: Mapped[uuid.UUID] = _fk("fr_datasets", "CASCADE")
    account_no: Mapped[str] = mapped_column(String(40), nullable=False)
    account_name: Mapped[str | None] = mapped_column(String(255))
    opening: Mapped[Decimal | None] = mapped_column(Money)
    debit: Mapped[Decimal] = mapped_column(Money, nullable=False)
    credit: Mapped[Decimal] = mapped_column(Money, nullable=False)
    closing: Mapped[Decimal | None] = mapped_column(Money)
    entry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class FrGlEntry(UUIDPk, _Dimensions, _Source, OrgOwned, Base):
    """A general ledger entry from a G/L entries export. in_period=false: before the period start
    (only kept when the export includes history; it forms the opening balance)."""

    __tablename__ = "fr_gl_entries"
    __table_args__ = (Index("ix_fr_gl_entries_dataset_account", "dataset_id", "account_no", "posting_date"),)

    dataset_id: Mapped[uuid.UUID] = _fk("fr_datasets", "CASCADE")
    posting_date: Mapped[date] = mapped_column(Date, nullable=False)
    in_period: Mapped[bool] = mapped_column(Boolean, nullable=False)
    entry_no: Mapped[str | None] = mapped_column(String(40))
    document_no: Mapped[str | None] = mapped_column(String(100))
    document_type: Mapped[str | None] = mapped_column(String(50))
    external_document_no: Mapped[str | None] = mapped_column(String(100))
    account_no: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    debit: Mapped[Decimal] = mapped_column(Money, nullable=False)
    credit: Mapped[Decimal] = mapped_column(Money, nullable=False)
    source_code: Mapped[str | None] = mapped_column(String(30))


class FrAssetRegister(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "fr_asset_registers"

    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    label: Mapped[str] = mapped_column(String(150), nullable=False)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_batches.id", ondelete="RESTRICT"), nullable=False, unique=True)
    source_file_id: Mapped[uuid.UUID] = _fk("uploaded_files")
    asset_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    totals: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)


class FrFixedAsset(UUIDPk, _Source, OrgOwned, Base):
    """One asset's movements for the register's period. Accumulated depreciation is a positive amount."""

    __tablename__ = "fr_fixed_assets"
    __table_args__ = (Index("ix_fr_fixed_assets_register", "register_id"),)

    register_id: Mapped[uuid.UUID] = _fk("fr_asset_registers", "CASCADE")
    asset_no: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    asset_class: Mapped[str | None] = mapped_column(String(100))
    branch: Mapped[str | None] = mapped_column(String(50))
    cost_opening: Mapped[Decimal] = mapped_column(Money, nullable=False)
    additions: Mapped[Decimal] = mapped_column(Money, nullable=False)
    disposals: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cost_closing: Mapped[Decimal] = mapped_column(Money, nullable=False)
    depreciation_opening: Mapped[Decimal] = mapped_column(Money, nullable=False)
    depreciation_charge: Mapped[Decimal] = mapped_column(Money, nullable=False)
    depreciation_disposals: Mapped[Decimal] = mapped_column(Money, nullable=False)
    depreciation_closing: Mapped[Decimal] = mapped_column(Money, nullable=False)
    disposal_proceeds: Mapped[Decimal] = mapped_column(Money, nullable=False)


class FrLoanPortfolio(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "fr_loan_portfolios"

    as_at: Mapped[date] = mapped_column(Date, nullable=False)
    label: Mapped[str] = mapped_column(String(150), nullable=False)
    import_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_batches.id", ondelete="RESTRICT"), nullable=False, unique=True)
    source_file_id: Mapped[uuid.UUID] = _fk("uploaded_files")
    loan_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    totals: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)


class FrLoan(UUIDPk, _Source, OrgOwned, Base):
    """One loan at the portfolio date. Member names are never stored (only a member number)."""

    __tablename__ = "fr_loans"
    __table_args__ = (Index("ix_fr_loans_portfolio", "portfolio_id"),)

    portfolio_id: Mapped[uuid.UUID] = _fk("fr_loan_portfolios", "CASCADE")
    loan_no: Mapped[str] = mapped_column(String(50), nullable=False)
    member_no: Mapped[str | None] = mapped_column(String(50))
    product: Mapped[str | None] = mapped_column(String(100))
    branch: Mapped[str | None] = mapped_column(String(50))
    disbursement_date: Mapped[date | None] = mapped_column(Date)
    balance: Mapped[Decimal] = mapped_column(Money, nullable=False)
    days_in_arrears: Mapped[int | None] = mapped_column(Integer)
    arrears_amount: Mapped[Decimal | None] = mapped_column(Money)
    classification: Mapped[str | None] = mapped_column(String(30))     # as supplied (normalised), else NULL
    provision: Mapped[Decimal | None] = mapped_column(Money)


class FrTemplate(UUIDPk, Timestamps, OrgOwned, Base):
    """An organisation's reporting template, versioned. Until an organisation customises it, the
    built-in default (domain/template.py) is used. Editing creates a new version; runs keep a
    snapshot of the version they used."""

    __tablename__ = "fr_templates"
    __table_args__ = (
        UniqueConstraint("organisation_id", "version"),
        Index("uq_fr_templates_current", "organisation_id", unique=True, postgresql_where=text("is_current")),
    )

    version: Mapped[int] = mapped_column(Integer, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)
    change_note: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)


class FrAccountMapping(UUIDPk, Timestamps, OrgOwned, Base):
    """Account -> report line, effective from/to (inclusive; NULL = open-ended). status 'suggested'
    mappings were proposed by the rules and still need a person to confirm them."""

    __tablename__ = "fr_account_mappings"
    __table_args__ = (
        Index("uq_fr_account_mappings_from", "organisation_id", "account_no",
              text("coalesce(effective_from, '0001-01-01'::date)"), unique=True),
        Index("ix_fr_account_mappings_org_account", "organisation_id", "account_no"),
    )

    account_no: Mapped[str] = mapped_column(String(40), nullable=False)
    line_code: Mapped[str] = mapped_column(String(50), nullable=False)
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), nullable=False)          # suggested | confirmed
    confidence: Mapped[str | None] = mapped_column(String(6))               # high | medium | low (suggestions)
    reason: Mapped[str | None] = mapped_column(String(300))
    updated_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)


class FrRun(UUIDPk, Timestamps, OrgOwned, Base):
    """A reporting run: inputs, the template and mappings used, and the complete results. Immutable."""

    __tablename__ = "fr_runs"
    __table_args__ = (
        UniqueConstraint("organisation_id", "run_number"),
        Index("ix_fr_runs_org_period", "organisation_id", "period_end"),
    )

    run_number: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    dataset_id: Mapped[uuid.UUID] = _fk("fr_datasets")
    comparative_dataset_id: Mapped[uuid.UUID | None] = _fk("fr_datasets", nullable=True)
    budget_dataset_id: Mapped[uuid.UUID | None] = _fk("fr_datasets", nullable=True)
    asset_register_id: Mapped[uuid.UUID | None] = _fk("fr_asset_registers", nullable=True)
    loan_portfolio_id: Mapped[uuid.UUID | None] = _fk("fr_loan_portfolios", nullable=True)
    filters: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    template_version: Mapped[str] = mapped_column(String(60), nullable=False)
    template_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    mapping_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)    # completed | completed_with_exceptions
    results: Mapped[dict] = mapped_column(JSONB, nullable=False)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False)
    exception_counts: Mapped[dict] = mapped_column(JSONB, nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)


class FrException(UUIDPk, Timestamps, OrgOwned, Base):
    __tablename__ = "fr_exceptions"
    __table_args__ = (Index("ix_fr_exceptions_run", "run_id", "severity"),)

    run_id: Mapped[uuid.UUID] = _fk("fr_runs", "CASCADE")
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(6), nullable=False)       # high | medium | low
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    account_no: Mapped[str | None] = mapped_column(String(40))
    line_code: Mapped[str | None] = mapped_column(String(50))
    amount: Mapped[Decimal | None] = mapped_column(Money)
    source_refs: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    steps: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    review_status: Mapped[str] = mapped_column(String(10), nullable=False, default="open")   # open | reviewed
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FrCommentary(UUIDPk, Timestamps, OrgOwned, Base):
    """Management commentary for a run, one text per section. origin records whether a person wrote it,
    or it came from the AI (and whether a person has edited it since)."""

    __tablename__ = "fr_commentary"
    __table_args__ = (UniqueConstraint("run_id", "section"),)

    run_id: Mapped[uuid.UUID] = _fk("fr_runs", "CASCADE")
    section: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    origin: Mapped[str] = mapped_column(String(10), nullable=False)        # user | ai | ai_edited
    ai_analysis_id: Mapped[uuid.UUID | None] = _fk("ai_analyses", "SET NULL", nullable=True)
    updated_by: Mapped[uuid.UUID | None] = _fk("users", "SET NULL", nullable=True)


# The Financial Analyst layer's tables live in the same agent (imported here so Alembic and the registry see them).
from app.agents.financial_reporting.analyst.models import (  # noqa: F401
    FaAnalysis,
    FaCommentary,
    FaForecast,
    FaObservation,
    FaSchedule,
    FaSettings,
)
