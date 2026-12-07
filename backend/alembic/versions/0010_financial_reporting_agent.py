"""Financial Reporting agent: chart of accounts, datasets, mappings, templates, runs. Additive only.

Also enables the new agent for organisations that already exist (an administrator can disable it
under Administration), and makes reporting runs immutable with a trigger.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-07
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('fr_account_mappings',
    sa.Column('account_no', sa.String(length=40), nullable=False),
    sa.Column('line_code', sa.String(length=50), nullable=False),
    sa.Column('effective_from', sa.Date(), nullable=True),
    sa.Column('effective_to', sa.Date(), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('confidence', sa.String(length=6), nullable=True),
    sa.Column('reason', sa.String(length=300), nullable=True),
    sa.Column('updated_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_account_mappings_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], name=op.f('fk_fr_account_mappings_updated_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_account_mappings'))
    )
    op.create_index('ix_fr_account_mappings_org_account', 'fr_account_mappings', ['organisation_id', 'account_no'], unique=False)
    op.create_index(op.f('ix_fr_account_mappings_organisation_id'), 'fr_account_mappings', ['organisation_id'], unique=False)
    op.create_index('uq_fr_account_mappings_from', 'fr_account_mappings', ['organisation_id', 'account_no', sa.literal_column("coalesce(effective_from, '0001-01-01'::date)")], unique=True)
    op.create_table('fr_templates',
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('is_current', sa.Boolean(), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('change_note', sa.String(length=500), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_fr_templates_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_templates_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_templates')),
    sa.UniqueConstraint('organisation_id', 'version', name=op.f('uq_fr_templates_organisation_id_version'))
    )
    op.create_index(op.f('ix_fr_templates_organisation_id'), 'fr_templates', ['organisation_id'], unique=False)
    op.create_index('uq_fr_templates_current', 'fr_templates', ['organisation_id'], unique=True, postgresql_where=sa.text('is_current'))
    op.create_table('fr_accounts',
    sa.Column('account_no', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('account_type', sa.String(length=20), nullable=False),
    sa.Column('nature', sa.String(length=12), nullable=True),
    sa.Column('income_balance', sa.String(length=20), nullable=True),
    sa.Column('category', sa.String(length=100), nullable=True),
    sa.Column('subcategory', sa.String(length=150), nullable=True),
    sa.Column('blocked', sa.Boolean(), nullable=False),
    sa.Column('source_batch_id', sa.UUID(), nullable=True),
    sa.Column('source_row_number', sa.Integer(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_accounts_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_batch_id'], ['import_batches.id'], name=op.f('fk_fr_accounts_source_batch_id_import_batches'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_accounts')),
    sa.UniqueConstraint('organisation_id', 'account_no', name=op.f('uq_fr_accounts_organisation_id_account_no'))
    )
    op.create_index(op.f('ix_fr_accounts_organisation_id'), 'fr_accounts', ['organisation_id'], unique=False)
    op.create_table('fr_asset_registers',
    sa.Column('period_start', sa.Date(), nullable=False),
    sa.Column('period_end', sa.Date(), nullable=False),
    sa.Column('label', sa.String(length=150), nullable=False),
    sa.Column('import_batch_id', sa.UUID(), nullable=False),
    sa.Column('source_file_id', sa.UUID(), nullable=False),
    sa.Column('asset_count', sa.Integer(), nullable=False),
    sa.Column('totals', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_fr_asset_registers_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], name=op.f('fk_fr_asset_registers_import_batch_id_import_batches'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_asset_registers_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_file_id'], ['uploaded_files.id'], name=op.f('fk_fr_asset_registers_source_file_id_uploaded_files'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_asset_registers')),
    sa.UniqueConstraint('import_batch_id', name=op.f('uq_fr_asset_registers_import_batch_id'))
    )
    op.create_index(op.f('ix_fr_asset_registers_organisation_id'), 'fr_asset_registers', ['organisation_id'], unique=False)
    op.create_table('fr_datasets',
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('label', sa.String(length=150), nullable=False),
    sa.Column('period_start', sa.Date(), nullable=False),
    sa.Column('period_end', sa.Date(), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('import_batch_id', sa.UUID(), nullable=False),
    sa.Column('source_file_id', sa.UUID(), nullable=False),
    sa.Column('has_opening', sa.Boolean(), nullable=False),
    sa.Column('has_movements', sa.Boolean(), nullable=False),
    sa.Column('has_closing', sa.Boolean(), nullable=False),
    sa.Column('dimensions', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('includes_history', sa.Boolean(), nullable=False),
    sa.Column('opening_dataset_id', sa.UUID(), nullable=True),
    sa.Column('totals', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('account_count', sa.Integer(), nullable=False),
    sa.Column('entry_count', sa.Integer(), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_fr_datasets_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], name=op.f('fk_fr_datasets_import_batch_id_import_batches'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['opening_dataset_id'], ['fr_datasets.id'], name=op.f('fk_fr_datasets_opening_dataset_id_fr_datasets'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_datasets_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_file_id'], ['uploaded_files.id'], name=op.f('fk_fr_datasets_source_file_id_uploaded_files'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_datasets')),
    sa.UniqueConstraint('import_batch_id', name=op.f('uq_fr_datasets_import_batch_id'))
    )
    op.create_index('ix_fr_datasets_org_period', 'fr_datasets', ['organisation_id', 'kind', 'period_end'], unique=False)
    op.create_index(op.f('ix_fr_datasets_organisation_id'), 'fr_datasets', ['organisation_id'], unique=False)
    op.create_table('fr_loan_portfolios',
    sa.Column('as_at', sa.Date(), nullable=False),
    sa.Column('label', sa.String(length=150), nullable=False),
    sa.Column('import_batch_id', sa.UUID(), nullable=False),
    sa.Column('source_file_id', sa.UUID(), nullable=False),
    sa.Column('loan_count', sa.Integer(), nullable=False),
    sa.Column('totals', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_fr_loan_portfolios_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], name=op.f('fk_fr_loan_portfolios_import_batch_id_import_batches'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_loan_portfolios_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_file_id'], ['uploaded_files.id'], name=op.f('fk_fr_loan_portfolios_source_file_id_uploaded_files'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_loan_portfolios')),
    sa.UniqueConstraint('import_batch_id', name=op.f('uq_fr_loan_portfolios_import_batch_id'))
    )
    op.create_index(op.f('ix_fr_loan_portfolios_organisation_id'), 'fr_loan_portfolios', ['organisation_id'], unique=False)
    op.create_table('fr_balances',
    sa.Column('dataset_id', sa.UUID(), nullable=False),
    sa.Column('account_no', sa.String(length=40), nullable=False),
    sa.Column('account_name', sa.String(length=255), nullable=True),
    sa.Column('opening', sa.Numeric(precision=20, scale=2), nullable=True),
    sa.Column('debit', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('credit', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('closing', sa.Numeric(precision=20, scale=2), nullable=True),
    sa.Column('entry_count', sa.Integer(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('branch', sa.String(length=50), nullable=True),
    sa.Column('department', sa.String(length=50), nullable=True),
    sa.Column('cost_centre', sa.String(length=50), nullable=True),
    sa.Column('dimension_1', sa.String(length=50), nullable=True),
    sa.Column('dimension_2', sa.String(length=50), nullable=True),
    sa.Column('import_row_id', sa.UUID(), nullable=True),
    sa.Column('source_row_number', sa.Integer(), nullable=True),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['dataset_id'], ['fr_datasets.id'], name=op.f('fk_fr_balances_dataset_id_fr_datasets'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['import_row_id'], ['import_rows.id'], name=op.f('fk_fr_balances_import_row_id_import_rows'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_balances_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_balances'))
    )
    op.create_index('ix_fr_balances_dataset_account', 'fr_balances', ['dataset_id', 'account_no'], unique=False)
    op.create_index(op.f('ix_fr_balances_organisation_id'), 'fr_balances', ['organisation_id'], unique=False)
    op.create_table('fr_fixed_assets',
    sa.Column('register_id', sa.UUID(), nullable=False),
    sa.Column('asset_no', sa.String(length=50), nullable=False),
    sa.Column('description', sa.String(length=255), nullable=False),
    sa.Column('asset_class', sa.String(length=100), nullable=True),
    sa.Column('branch', sa.String(length=50), nullable=True),
    sa.Column('cost_opening', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('additions', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('disposals', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('cost_closing', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('depreciation_opening', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('depreciation_charge', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('depreciation_disposals', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('depreciation_closing', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('disposal_proceeds', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('import_row_id', sa.UUID(), nullable=True),
    sa.Column('source_row_number', sa.Integer(), nullable=True),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['import_row_id'], ['import_rows.id'], name=op.f('fk_fr_fixed_assets_import_row_id_import_rows'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_fixed_assets_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['register_id'], ['fr_asset_registers.id'], name=op.f('fk_fr_fixed_assets_register_id_fr_asset_registers'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_fixed_assets'))
    )
    op.create_index(op.f('ix_fr_fixed_assets_organisation_id'), 'fr_fixed_assets', ['organisation_id'], unique=False)
    op.create_index('ix_fr_fixed_assets_register', 'fr_fixed_assets', ['register_id'], unique=False)
    op.create_table('fr_gl_entries',
    sa.Column('dataset_id', sa.UUID(), nullable=False),
    sa.Column('posting_date', sa.Date(), nullable=False),
    sa.Column('in_period', sa.Boolean(), nullable=False),
    sa.Column('entry_no', sa.String(length=40), nullable=True),
    sa.Column('document_no', sa.String(length=100), nullable=True),
    sa.Column('document_type', sa.String(length=50), nullable=True),
    sa.Column('external_document_no', sa.String(length=100), nullable=True),
    sa.Column('account_no', sa.String(length=40), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('debit', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('credit', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('source_code', sa.String(length=30), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('branch', sa.String(length=50), nullable=True),
    sa.Column('department', sa.String(length=50), nullable=True),
    sa.Column('cost_centre', sa.String(length=50), nullable=True),
    sa.Column('dimension_1', sa.String(length=50), nullable=True),
    sa.Column('dimension_2', sa.String(length=50), nullable=True),
    sa.Column('import_row_id', sa.UUID(), nullable=True),
    sa.Column('source_row_number', sa.Integer(), nullable=True),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['dataset_id'], ['fr_datasets.id'], name=op.f('fk_fr_gl_entries_dataset_id_fr_datasets'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['import_row_id'], ['import_rows.id'], name=op.f('fk_fr_gl_entries_import_row_id_import_rows'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_gl_entries_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_gl_entries'))
    )
    op.create_index('ix_fr_gl_entries_dataset_account', 'fr_gl_entries', ['dataset_id', 'account_no', 'posting_date'], unique=False)
    op.create_index(op.f('ix_fr_gl_entries_organisation_id'), 'fr_gl_entries', ['organisation_id'], unique=False)
    op.create_table('fr_loans',
    sa.Column('portfolio_id', sa.UUID(), nullable=False),
    sa.Column('loan_no', sa.String(length=50), nullable=False),
    sa.Column('member_no', sa.String(length=50), nullable=True),
    sa.Column('product', sa.String(length=100), nullable=True),
    sa.Column('branch', sa.String(length=50), nullable=True),
    sa.Column('disbursement_date', sa.Date(), nullable=True),
    sa.Column('balance', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('days_in_arrears', sa.Integer(), nullable=True),
    sa.Column('arrears_amount', sa.Numeric(precision=20, scale=2), nullable=True),
    sa.Column('classification', sa.String(length=30), nullable=True),
    sa.Column('provision', sa.Numeric(precision=20, scale=2), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('import_row_id', sa.UUID(), nullable=True),
    sa.Column('source_row_number', sa.Integer(), nullable=True),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['import_row_id'], ['import_rows.id'], name=op.f('fk_fr_loans_import_row_id_import_rows'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_loans_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['portfolio_id'], ['fr_loan_portfolios.id'], name=op.f('fk_fr_loans_portfolio_id_fr_loan_portfolios'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_loans'))
    )
    op.create_index(op.f('ix_fr_loans_organisation_id'), 'fr_loans', ['organisation_id'], unique=False)
    op.create_index('ix_fr_loans_portfolio', 'fr_loans', ['portfolio_id'], unique=False)
    op.create_table('fr_runs',
    sa.Column('run_number', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('period_start', sa.Date(), nullable=False),
    sa.Column('period_end', sa.Date(), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('dataset_id', sa.UUID(), nullable=False),
    sa.Column('comparative_dataset_id', sa.UUID(), nullable=True),
    sa.Column('budget_dataset_id', sa.UUID(), nullable=True),
    sa.Column('asset_register_id', sa.UUID(), nullable=True),
    sa.Column('loan_portfolio_id', sa.UUID(), nullable=True),
    sa.Column('filters', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('template_version', sa.String(length=60), nullable=False),
    sa.Column('template_snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('mapping_snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('results', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('summary', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('exception_counts', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('input_fingerprint', sa.String(length=64), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['asset_register_id'], ['fr_asset_registers.id'], name=op.f('fk_fr_runs_asset_register_id_fr_asset_registers'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['budget_dataset_id'], ['fr_datasets.id'], name=op.f('fk_fr_runs_budget_dataset_id_fr_datasets'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['comparative_dataset_id'], ['fr_datasets.id'], name=op.f('fk_fr_runs_comparative_dataset_id_fr_datasets'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_fr_runs_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['dataset_id'], ['fr_datasets.id'], name=op.f('fk_fr_runs_dataset_id_fr_datasets'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['loan_portfolio_id'], ['fr_loan_portfolios.id'], name=op.f('fk_fr_runs_loan_portfolio_id_fr_loan_portfolios'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_runs_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_runs')),
    sa.UniqueConstraint('organisation_id', 'run_number', name=op.f('uq_fr_runs_organisation_id_run_number'))
    )
    op.create_index('ix_fr_runs_org_period', 'fr_runs', ['organisation_id', 'period_end'], unique=False)
    op.create_index(op.f('ix_fr_runs_organisation_id'), 'fr_runs', ['organisation_id'], unique=False)
    op.create_table('fr_commentary',
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('section', sa.String(length=30), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('origin', sa.String(length=10), nullable=False),
    sa.Column('ai_analysis_id', sa.UUID(), nullable=True),
    sa.Column('updated_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['ai_analysis_id'], ['ai_analyses.id'], name=op.f('fk_fr_commentary_ai_analysis_id_ai_analyses'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_commentary_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['run_id'], ['fr_runs.id'], name=op.f('fk_fr_commentary_run_id_fr_runs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], name=op.f('fk_fr_commentary_updated_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_commentary')),
    sa.UniqueConstraint('run_id', 'section', name=op.f('uq_fr_commentary_run_id_section'))
    )
    op.create_index(op.f('ix_fr_commentary_organisation_id'), 'fr_commentary', ['organisation_id'], unique=False)
    op.create_table('fr_exceptions',
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('category', sa.String(length=40), nullable=False),
    sa.Column('severity', sa.String(length=6), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('account_no', sa.String(length=40), nullable=True),
    sa.Column('line_code', sa.String(length=50), nullable=True),
    sa.Column('amount', sa.Numeric(precision=20, scale=2), nullable=True),
    sa.Column('source_refs', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('review_status', sa.String(length=10), nullable=False),
    sa.Column('review_note', sa.Text(), nullable=True),
    sa.Column('reviewed_by', sa.UUID(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_fr_exceptions_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], name=op.f('fk_fr_exceptions_reviewed_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['run_id'], ['fr_runs.id'], name=op.f('fk_fr_exceptions_run_id_fr_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_fr_exceptions'))
    )
    op.create_index(op.f('ix_fr_exceptions_organisation_id'), 'fr_exceptions', ['organisation_id'], unique=False)
    op.create_index('ix_fr_exceptions_run', 'fr_exceptions', ['run_id', 'severity'], unique=False)

    # Runs are evidence of what was reported: never changed or deleted once written (D-104).
    op.execute("""
        CREATE FUNCTION fr_runs_immutable() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'fr_runs rows cannot be changed or deleted';
        END $$ LANGUAGE plpgsql;
        CREATE TRIGGER fr_runs_immutable BEFORE UPDATE OR DELETE ON fr_runs
          FOR EACH ROW EXECUTE FUNCTION fr_runs_immutable();
    """)
    op.execute("""
        INSERT INTO organisation_agents (id, organisation_id, agent_code, enabled, created_at, updated_at)
        SELECT gen_random_uuid(), o.id, 'financial_reporting', true, now(), now() FROM organisations o
        WHERE NOT EXISTS (SELECT 1 FROM organisation_agents a
                          WHERE a.organisation_id = o.id AND a.agent_code = 'financial_reporting')
    """)

def downgrade() -> None:
    op.execute("DELETE FROM organisation_agents WHERE agent_code = 'financial_reporting'")
    op.execute("DROP TRIGGER IF EXISTS fr_runs_immutable ON fr_runs")
    op.execute("DROP FUNCTION IF EXISTS fr_runs_immutable()")
    op.drop_index('ix_fr_exceptions_run', table_name='fr_exceptions')
    op.drop_index(op.f('ix_fr_exceptions_organisation_id'), table_name='fr_exceptions')
    op.drop_table('fr_exceptions')
    op.drop_index(op.f('ix_fr_commentary_organisation_id'), table_name='fr_commentary')
    op.drop_table('fr_commentary')
    op.drop_index(op.f('ix_fr_runs_organisation_id'), table_name='fr_runs')
    op.drop_index('ix_fr_runs_org_period', table_name='fr_runs')
    op.drop_table('fr_runs')
    op.drop_index('ix_fr_loans_portfolio', table_name='fr_loans')
    op.drop_index(op.f('ix_fr_loans_organisation_id'), table_name='fr_loans')
    op.drop_table('fr_loans')
    op.drop_index(op.f('ix_fr_gl_entries_organisation_id'), table_name='fr_gl_entries')
    op.drop_index('ix_fr_gl_entries_dataset_account', table_name='fr_gl_entries')
    op.drop_table('fr_gl_entries')
    op.drop_index('ix_fr_fixed_assets_register', table_name='fr_fixed_assets')
    op.drop_index(op.f('ix_fr_fixed_assets_organisation_id'), table_name='fr_fixed_assets')
    op.drop_table('fr_fixed_assets')
    op.drop_index(op.f('ix_fr_balances_organisation_id'), table_name='fr_balances')
    op.drop_index('ix_fr_balances_dataset_account', table_name='fr_balances')
    op.drop_table('fr_balances')
    op.drop_index(op.f('ix_fr_loan_portfolios_organisation_id'), table_name='fr_loan_portfolios')
    op.drop_table('fr_loan_portfolios')
    op.drop_index(op.f('ix_fr_datasets_organisation_id'), table_name='fr_datasets')
    op.drop_index('ix_fr_datasets_org_period', table_name='fr_datasets')
    op.drop_table('fr_datasets')
    op.drop_index(op.f('ix_fr_asset_registers_organisation_id'), table_name='fr_asset_registers')
    op.drop_table('fr_asset_registers')
    op.drop_index(op.f('ix_fr_accounts_organisation_id'), table_name='fr_accounts')
    op.drop_table('fr_accounts')
    op.drop_index('uq_fr_templates_current', table_name='fr_templates', postgresql_where=sa.text('is_current'))
    op.drop_index(op.f('ix_fr_templates_organisation_id'), table_name='fr_templates')
    op.drop_table('fr_templates')
    op.drop_index('uq_fr_account_mappings_from', table_name='fr_account_mappings')
    op.drop_index(op.f('ix_fr_account_mappings_organisation_id'), table_name='fr_account_mappings')
    op.drop_index('ix_fr_account_mappings_org_account', table_name='fr_account_mappings')
    op.drop_table('fr_account_mappings')
