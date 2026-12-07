"""operations hub agents and import foundation

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-04 16:12:06.418673
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('import_profiles',
    sa.Column('profile_key', sa.UUID(), nullable=False),
    sa.Column('target_schema', sa.String(length=100), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('is_current', sa.Boolean(), nullable=False),
    sa.Column('retired', sa.Boolean(), nullable=False),
    sa.Column('header_fingerprint', sa.String(length=64), nullable=False),
    sa.Column('sample_headers', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('change_note', sa.String(length=500), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_import_profiles_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_import_profiles_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_import_profiles')),
    sa.UniqueConstraint('organisation_id', 'profile_key', 'version', name=op.f('uq_import_profiles_organisation_id_profile_key_version'))
    )
    op.create_index('ix_import_profiles_lookup', 'import_profiles', ['organisation_id', 'target_schema', 'header_fingerprint'], unique=False)
    op.create_index(op.f('ix_import_profiles_organisation_id'), 'import_profiles', ['organisation_id'], unique=False)
    op.create_index('uq_import_profiles_current', 'import_profiles', ['organisation_id', 'profile_key'], unique=True, postgresql_where=sa.text('is_current'))
    op.create_table('organisation_agents',
    sa.Column('agent_code', sa.String(length=64), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_organisation_agents_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_organisation_agents')),
    sa.UniqueConstraint('organisation_id', 'agent_code', name=op.f('uq_organisation_agents_organisation_id_agent_code'))
    )
    op.create_index(op.f('ix_organisation_agents_organisation_id'), 'organisation_agents', ['organisation_id'], unique=False)
    op.create_table('uploaded_files',
    sa.Column('agent_code', sa.String(length=64), nullable=False),
    sa.Column('purpose', sa.String(length=100), nullable=False),
    sa.Column('original_filename', sa.String(length=255), nullable=False),
    sa.Column('declared_content_type', sa.String(length=150), nullable=True),
    sa.Column('detected_format', sa.String(length=20), nullable=False),
    sa.Column('size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('storage_key', sa.String(length=500), nullable=False),
    sa.Column('uploaded_by', sa.UUID(), nullable=True),
    sa.Column('retention_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_uploaded_files_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['uploaded_by'], ['users.id'], name=op.f('fk_uploaded_files_uploaded_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_uploaded_files'))
    )
    op.create_index('ix_uploaded_files_org_sha', 'uploaded_files', ['organisation_id', 'sha256'], unique=False)
    op.create_index(op.f('ix_uploaded_files_organisation_id'), 'uploaded_files', ['organisation_id'], unique=False)
    op.create_table('import_batches',
    sa.Column('agent_code', sa.String(length=64), nullable=False),
    sa.Column('target_schema', sa.String(length=100), nullable=False),
    sa.Column('uploaded_file_id', sa.UUID(), nullable=False),
    sa.Column('profile_id', sa.UUID(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('context', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('mapping', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('table_meta', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('report', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('summary', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('accepted_by', sa.UUID(), nullable=True),
    sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('discarded_by', sa.UUID(), nullable=True),
    sa.Column('discarded_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('discard_reason', sa.Text(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['accepted_by'], ['users.id'], name=op.f('fk_import_batches_accepted_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_import_batches_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['discarded_by'], ['users.id'], name=op.f('fk_import_batches_discarded_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_import_batches_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['profile_id'], ['import_profiles.id'], name=op.f('fk_import_batches_profile_id_import_profiles'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['uploaded_file_id'], ['uploaded_files.id'], name=op.f('fk_import_batches_uploaded_file_id_uploaded_files'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_import_batches'))
    )
    op.create_index('ix_import_batches_org_schema_status', 'import_batches', ['organisation_id', 'target_schema', 'status'], unique=False)
    op.create_index(op.f('ix_import_batches_organisation_id'), 'import_batches', ['organisation_id'], unique=False)
    op.create_table('bank_statements',
    sa.Column('bank_account_id', sa.UUID(), nullable=False),
    sa.Column('import_batch_id', sa.UUID(), nullable=False),
    sa.Column('source_file_id', sa.UUID(), nullable=False),
    sa.Column('period_start', sa.Date(), nullable=False),
    sa.Column('period_end', sa.Date(), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('opening_balance', sa.Numeric(precision=20, scale=2), nullable=True),
    sa.Column('closing_balance', sa.Numeric(precision=20, scale=2), nullable=True),
    sa.Column('total_debits', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('total_credits', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('transaction_count', sa.Integer(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['bank_account_id'], ['bank_accounts.id'], name=op.f('fk_bank_statements_bank_account_id_bank_accounts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], name=op.f('fk_bank_statements_import_batch_id_import_batches'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_bank_statements_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_file_id'], ['uploaded_files.id'], name=op.f('fk_bank_statements_source_file_id_uploaded_files'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_bank_statements')),
    sa.UniqueConstraint('import_batch_id', name=op.f('uq_bank_statements_import_batch_id'))
    )
    op.create_index('ix_bank_statements_account_period', 'bank_statements', ['bank_account_id', 'period_end'], unique=False)
    op.create_index(op.f('ix_bank_statements_organisation_id'), 'bank_statements', ['organisation_id'], unique=False)
    op.create_table('cashbook_extracts',
    sa.Column('bank_account_id', sa.UUID(), nullable=False),
    sa.Column('cashbook_account_id', sa.UUID(), nullable=True),
    sa.Column('import_batch_id', sa.UUID(), nullable=False),
    sa.Column('source_file_id', sa.UUID(), nullable=False),
    sa.Column('period_start', sa.Date(), nullable=False),
    sa.Column('period_end', sa.Date(), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('opening_balance', sa.Numeric(precision=20, scale=2), nullable=True),
    sa.Column('closing_balance', sa.Numeric(precision=20, scale=2), nullable=True),
    sa.Column('total_debits', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('total_credits', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('transaction_count', sa.Integer(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['bank_account_id'], ['bank_accounts.id'], name=op.f('fk_cashbook_extracts_bank_account_id_bank_accounts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['cashbook_account_id'], ['cashbook_accounts.id'], name=op.f('fk_cashbook_extracts_cashbook_account_id_cashbook_accounts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], name=op.f('fk_cashbook_extracts_import_batch_id_import_batches'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_cashbook_extracts_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_file_id'], ['uploaded_files.id'], name=op.f('fk_cashbook_extracts_source_file_id_uploaded_files'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cashbook_extracts')),
    sa.UniqueConstraint('import_batch_id', name=op.f('uq_cashbook_extracts_import_batch_id'))
    )
    op.create_index('ix_cashbook_extracts_account_period', 'cashbook_extracts', ['bank_account_id', 'period_end'], unique=False)
    op.create_index(op.f('ix_cashbook_extracts_organisation_id'), 'cashbook_extracts', ['organisation_id'], unique=False)
    op.create_table('import_rows',
    sa.Column('batch_id', sa.UUID(), nullable=False),
    sa.Column('row_number', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('raw', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('normalised', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('issues', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['batch_id'], ['import_batches.id'], name=op.f('fk_import_rows_batch_id_import_batches'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_import_rows_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_import_rows')),
    sa.UniqueConstraint('batch_id', 'row_number', name=op.f('uq_import_rows_batch_id_row_number'))
    )
    op.create_index('ix_import_rows_batch_status', 'import_rows', ['batch_id', 'status'], unique=False)
    op.create_index(op.f('ix_import_rows_organisation_id'), 'import_rows', ['organisation_id'], unique=False)
    op.create_table('bank_transactions',
    sa.Column('bank_account_id', sa.UUID(), nullable=False),
    sa.Column('statement_id', sa.UUID(), nullable=False),
    sa.Column('transaction_date', sa.Date(), nullable=False),
    sa.Column('value_date', sa.Date(), nullable=True),
    sa.Column('reference', sa.String(length=200), nullable=True),
    sa.Column('running_balance', sa.Numeric(precision=20, scale=2), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.Column('source_file_id', sa.UUID(), nullable=False),
    sa.Column('import_batch_id', sa.UUID(), nullable=False),
    sa.Column('import_row_id', sa.UUID(), nullable=False),
    sa.Column('source_row_number', sa.Integer(), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('debit', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('credit', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('signed_amount', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('original_values', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('normalised_values', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('validation_status', sa.String(length=10), nullable=False),
    sa.Column('match_status', sa.String(length=20), nullable=False),
    sa.CheckConstraint('debit >= 0 AND credit >= 0 AND (debit = 0 OR credit = 0)', name=op.f('ck_bank_transactions_one_side')),
    sa.ForeignKeyConstraint(['bank_account_id'], ['bank_accounts.id'], name=op.f('fk_bank_transactions_bank_account_id_bank_accounts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], name=op.f('fk_bank_transactions_import_batch_id_import_batches'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['import_row_id'], ['import_rows.id'], name=op.f('fk_bank_transactions_import_row_id_import_rows'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_bank_transactions_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_file_id'], ['uploaded_files.id'], name=op.f('fk_bank_transactions_source_file_id_uploaded_files'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['statement_id'], ['bank_statements.id'], name=op.f('fk_bank_transactions_statement_id_bank_statements'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_bank_transactions')),
    sa.UniqueConstraint('import_row_id', name=op.f('uq_bank_transactions_import_row_id'))
    )
    op.create_index(op.f('ix_bank_transactions_import_batch_id'), 'bank_transactions', ['import_batch_id'], unique=False)
    op.create_index(op.f('ix_bank_transactions_organisation_id'), 'bank_transactions', ['organisation_id'], unique=False)
    op.create_index(op.f('ix_bank_transactions_statement_id'), 'bank_transactions', ['statement_id'], unique=False)
    op.create_index('ix_bank_txn_account_amount', 'bank_transactions', ['bank_account_id', 'signed_amount'], unique=False)
    op.create_index('ix_bank_txn_account_date', 'bank_transactions', ['bank_account_id', 'transaction_date'], unique=False)
    op.create_table('cashbook_transactions',
    sa.Column('bank_account_id', sa.UUID(), nullable=False),
    sa.Column('extract_id', sa.UUID(), nullable=False),
    sa.Column('posting_date', sa.Date(), nullable=False),
    sa.Column('document_no', sa.String(length=100), nullable=True),
    sa.Column('external_document_no', sa.String(length=100), nullable=True),
    sa.Column('account_no', sa.String(length=50), nullable=True),
    sa.Column('source_system', sa.String(length=100), nullable=True),
    sa.Column('branch_code', sa.String(length=50), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.Column('source_file_id', sa.UUID(), nullable=False),
    sa.Column('import_batch_id', sa.UUID(), nullable=False),
    sa.Column('import_row_id', sa.UUID(), nullable=False),
    sa.Column('source_row_number', sa.Integer(), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('debit', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('credit', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('signed_amount', sa.Numeric(precision=20, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('original_values', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('normalised_values', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('validation_status', sa.String(length=10), nullable=False),
    sa.Column('match_status', sa.String(length=20), nullable=False),
    sa.CheckConstraint('debit >= 0 AND credit >= 0 AND (debit = 0 OR credit = 0)', name=op.f('ck_cashbook_transactions_one_side')),
    sa.ForeignKeyConstraint(['bank_account_id'], ['bank_accounts.id'], name=op.f('fk_cashbook_transactions_bank_account_id_bank_accounts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['extract_id'], ['cashbook_extracts.id'], name=op.f('fk_cashbook_transactions_extract_id_cashbook_extracts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['import_batch_id'], ['import_batches.id'], name=op.f('fk_cashbook_transactions_import_batch_id_import_batches'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['import_row_id'], ['import_rows.id'], name=op.f('fk_cashbook_transactions_import_row_id_import_rows'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_cashbook_transactions_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_file_id'], ['uploaded_files.id'], name=op.f('fk_cashbook_transactions_source_file_id_uploaded_files'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cashbook_transactions')),
    sa.UniqueConstraint('import_row_id', name=op.f('uq_cashbook_transactions_import_row_id'))
    )
    op.create_index(op.f('ix_cashbook_transactions_extract_id'), 'cashbook_transactions', ['extract_id'], unique=False)
    op.create_index(op.f('ix_cashbook_transactions_import_batch_id'), 'cashbook_transactions', ['import_batch_id'], unique=False)
    op.create_index(op.f('ix_cashbook_transactions_organisation_id'), 'cashbook_transactions', ['organisation_id'], unique=False)
    op.create_index('ix_cb_txn_account_amount', 'cashbook_transactions', ['bank_account_id', 'signed_amount'], unique=False)
    op.create_index('ix_cb_txn_account_date', 'cashbook_transactions', ['bank_account_id', 'posting_date'], unique=False)

    # Data: Bank Reconciliation becomes the first agent of the Operations Hub.
    # 1) enable it for every existing organisation
    op.execute("""
        INSERT INTO organisation_agents (id, organisation_id, agent_code, enabled, created_at, updated_at)
        SELECT gen_random_uuid(), id, 'bank_reconciliation', true, now(), now() FROM organisations
    """)
    # 2) move organisation setting overrides into the agent's namespace
    op.execute("""
        UPDATE system_settings SET key = 'bank_reconciliation.' || key
        WHERE organisation_id IS NOT NULL AND (key LIKE 'matching.%' OR key LIKE 'reconciliation.%')
    """)
    # Global defaults and permission codes are re-synced by `python -m app.cli sync-reference-data`.


def downgrade() -> None:
    op.execute("""
        UPDATE system_settings SET key = substring(key from length('bank_reconciliation.') + 1)
        WHERE organisation_id IS NOT NULL AND key LIKE 'bank_reconciliation.%'
    """)
    op.drop_index('ix_cb_txn_account_date', table_name='cashbook_transactions')
    op.drop_index('ix_cb_txn_account_amount', table_name='cashbook_transactions')
    op.drop_index(op.f('ix_cashbook_transactions_organisation_id'), table_name='cashbook_transactions')
    op.drop_index(op.f('ix_cashbook_transactions_import_batch_id'), table_name='cashbook_transactions')
    op.drop_index(op.f('ix_cashbook_transactions_extract_id'), table_name='cashbook_transactions')
    op.drop_table('cashbook_transactions')
    op.drop_index('ix_bank_txn_account_date', table_name='bank_transactions')
    op.drop_index('ix_bank_txn_account_amount', table_name='bank_transactions')
    op.drop_index(op.f('ix_bank_transactions_statement_id'), table_name='bank_transactions')
    op.drop_index(op.f('ix_bank_transactions_organisation_id'), table_name='bank_transactions')
    op.drop_index(op.f('ix_bank_transactions_import_batch_id'), table_name='bank_transactions')
    op.drop_table('bank_transactions')
    op.drop_index(op.f('ix_import_rows_organisation_id'), table_name='import_rows')
    op.drop_index('ix_import_rows_batch_status', table_name='import_rows')
    op.drop_table('import_rows')
    op.drop_index(op.f('ix_cashbook_extracts_organisation_id'), table_name='cashbook_extracts')
    op.drop_index('ix_cashbook_extracts_account_period', table_name='cashbook_extracts')
    op.drop_table('cashbook_extracts')
    op.drop_index(op.f('ix_bank_statements_organisation_id'), table_name='bank_statements')
    op.drop_index('ix_bank_statements_account_period', table_name='bank_statements')
    op.drop_table('bank_statements')
    op.drop_index(op.f('ix_import_batches_organisation_id'), table_name='import_batches')
    op.drop_index('ix_import_batches_org_schema_status', table_name='import_batches')
    op.drop_table('import_batches')
    op.drop_index(op.f('ix_uploaded_files_organisation_id'), table_name='uploaded_files')
    op.drop_index('ix_uploaded_files_org_sha', table_name='uploaded_files')
    op.drop_table('uploaded_files')
    op.drop_index(op.f('ix_organisation_agents_organisation_id'), table_name='organisation_agents')
    op.drop_table('organisation_agents')
    op.drop_index('uq_import_profiles_current', table_name='import_profiles', postgresql_where=sa.text('is_current'))
    op.drop_index(op.f('ix_import_profiles_organisation_id'), table_name='import_profiles')
    op.drop_index('ix_import_profiles_lookup', table_name='import_profiles')
    op.drop_table('import_profiles')
