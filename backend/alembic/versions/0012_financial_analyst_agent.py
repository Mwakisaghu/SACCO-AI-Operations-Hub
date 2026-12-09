"""Financial Analyst agent (independent, Claude-powered): settings, uploads, schedules, runs.

1. Removes the earlier, unreleased financial analyst that lived inside Financial Reporting (revision 0011 of that
   version: fa_* tables, their immutability triggers, its settings overrides and queued monitoring jobs), if
   present. On a new database there is nothing to remove.
2. Creates the analyst_* tables. Finished runs are immutable (trigger).
3. Enables the new agent for existing organisations (an administrator can disable it under Administration).

Financial Reporting and Bank Reconciliation tables are not changed.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-09
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = '0012'
down_revision: str | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


OLD_TABLES = ("fa_observations", "fa_commentary", "fa_settings", "fa_forecasts", "fa_analyses", "fa_schedules")


def upgrade() -> None:
    # 1. The earlier analyst (only on databases that applied its revision 0011).
    for table in OLD_TABLES:  # dropping a table drops its triggers
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    for table in ("fa_analyses", "fa_forecasts"):
        op.execute(f"DROP FUNCTION IF EXISTS {table}_immutable()")
    op.execute("DELETE FROM system_settings WHERE key LIKE 'financial\\_reporting.analyst.%'")
    op.execute("DELETE FROM permissions WHERE code LIKE 'financial\\_reporting.analyst.%'")
    op.execute("UPDATE operation_runs SET status = 'failed', finished_at = now(), "
               "error = 'The earlier financial analyst was removed; use the Financial Analyst agent.' "
               "WHERE agent_code = 'financial_reporting' AND run_type = 'fa_monitoring' "
               "AND status IN ('queued', 'running')")

    # 2. New tables.
    op.create_table('analyst_schedules',
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('request', sa.Text(), nullable=False),
    sa.Column('quick_action', sa.String(length=40), nullable=True),
    sa.Column('parameters', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('frequency', sa.String(length=10), nullable=False),
    sa.Column('time_of_day', sa.String(length=5), nullable=False),
    sa.Column('weekday', sa.Integer(), nullable=True),
    sa.Column('day_of_month', sa.Integer(), nullable=True),
    sa.Column('run_on', sa.String(length=10), nullable=True),
    sa.Column('period_rule', sa.String(length=20), nullable=False),
    sa.Column('on_unchanged', sa.String(length=20), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('next_run_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('retry_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('retry_of', sa.DateTime(timezone=True), nullable=True),
    sa.Column('retries', sa.Integer(), nullable=False),
    sa.Column('last_run_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_status', sa.String(length=30), nullable=True),
    sa.Column('last_message', sa.Text(), nullable=True),
    sa.Column('last_run_id', sa.UUID(), nullable=True),
    sa.Column('last_fingerprint', sa.String(length=64), nullable=True),
    sa.Column('consecutive_failures', sa.Integer(), nullable=False),
    sa.Column('run_as_user_id', sa.UUID(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('updated_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_analyst_schedules_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_analyst_schedules_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['run_as_user_id'], ['users.id'], name=op.f('fk_analyst_schedules_run_as_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], name=op.f('fk_analyst_schedules_updated_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analyst_schedules'))
    )
    op.create_index('ix_analyst_schedules_due', 'analyst_schedules', ['enabled', 'next_run_at'], unique=False)
    op.create_index(op.f('ix_analyst_schedules_organisation_id'), 'analyst_schedules', ['organisation_id'], unique=False)
    op.create_table('analyst_settings',
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('model', sa.String(length=100), nullable=True),
    sa.Column('api_key_encrypted', sa.Text(), nullable=True),
    sa.Column('api_key_hint', sa.String(length=12), nullable=True),
    sa.Column('api_key_set_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('api_key_set_by', sa.UUID(), nullable=True),
    sa.Column('last_test_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_test_ok', sa.Boolean(), nullable=True),
    sa.Column('last_test_message', sa.Text(), nullable=True),
    sa.Column('updated_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['api_key_set_by'], ['users.id'], name=op.f('fk_analyst_settings_api_key_set_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_analyst_settings_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], name=op.f('fk_analyst_settings_updated_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analyst_settings')),
    sa.UniqueConstraint('organisation_id', name=op.f('uq_analyst_settings_organisation_id'))
    )
    op.create_index(op.f('ix_analyst_settings_organisation_id'), 'analyst_settings', ['organisation_id'], unique=False)
    op.create_table('analyst_uploads',
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('description', sa.String(length=300), nullable=True),
    sa.Column('file_format', sa.String(length=10), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('storage_key', sa.String(length=500), nullable=False),
    sa.Column('sheet_name', sa.String(length=100), nullable=True),
    sa.Column('headers', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('rows', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('row_count', sa.Integer(), nullable=False),
    sa.Column('truncated', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_analyst_uploads_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_analyst_uploads_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analyst_uploads'))
    )
    op.create_index('ix_analyst_uploads_org_created', 'analyst_uploads', ['organisation_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_analyst_uploads_organisation_id'), 'analyst_uploads', ['organisation_id'], unique=False)
    op.create_table('analyst_runs',
    sa.Column('run_number', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('request', sa.Text(), nullable=False),
    sa.Column('quick_action', sa.String(length=40), nullable=True),
    sa.Column('parameters', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('trigger', sa.String(length=20), nullable=False),
    sa.Column('schedule_id', sa.UUID(), nullable=True),
    sa.Column('scheduled_for', sa.DateTime(timezone=True), nullable=True),
    sa.Column('attempt', sa.Integer(), nullable=False),
    sa.Column('parent_run_id', sa.UUID(), nullable=True),
    sa.Column('operation_run_id', sa.UUID(), nullable=True),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('message', sa.Text(), nullable=True),
    sa.Column('stages', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('instructions_sha256', sa.String(length=64), nullable=True),
    sa.Column('skills', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('data_used', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('data_fingerprint', sa.String(length=64), nullable=True),
    sa.Column('facts', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('tool_calls', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('result', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('checks', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('revised', sa.Boolean(), nullable=False),
    sa.Column('model', sa.String(length=100), nullable=True),
    sa.Column('input_tokens', sa.Integer(), nullable=True),
    sa.Column('output_tokens', sa.Integer(), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_analyst_runs_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['operation_run_id'], ['operation_runs.id'], name=op.f('fk_analyst_runs_operation_run_id_operation_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_analyst_runs_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['parent_run_id'], ['analyst_runs.id'], name=op.f('fk_analyst_runs_parent_run_id_analyst_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['schedule_id'], ['analyst_schedules.id'], name=op.f('fk_analyst_runs_schedule_id_analyst_schedules'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analyst_runs')),
    sa.UniqueConstraint('organisation_id', 'run_number', name=op.f('uq_analyst_runs_organisation_id_run_number'))
    )
    op.create_index('ix_analyst_runs_org_created', 'analyst_runs', ['organisation_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_analyst_runs_organisation_id'), 'analyst_runs', ['organisation_id'], unique=False)
    op.create_index('uq_analyst_runs_occurrence', 'analyst_runs', ['schedule_id', 'scheduled_for', 'attempt'], unique=True, postgresql_where=sa.text('schedule_id IS NOT NULL'))
    op.execute("""
        CREATE FUNCTION analyst_runs_immutable() RETURNS trigger AS $$
        BEGIN
          IF OLD.status IN ('completed', 'completed_with_issues', 'failed', 'skipped') THEN
            RAISE EXCEPTION 'finished analyst_runs rows cannot be changed or deleted';
          END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END $$ LANGUAGE plpgsql;
        CREATE TRIGGER analyst_runs_immutable BEFORE UPDATE OR DELETE ON analyst_runs
          FOR EACH ROW EXECUTE FUNCTION analyst_runs_immutable();
    """)

    # 3. Enable for existing organisations.
    op.execute("""
        INSERT INTO organisation_agents (id, organisation_id, agent_code, enabled, created_at, updated_at)
        SELECT gen_random_uuid(), o.id, 'financial_analyst', true, now(), now() FROM organisations o
        WHERE NOT EXISTS (SELECT 1 FROM organisation_agents a
                          WHERE a.organisation_id = o.id AND a.agent_code = 'financial_analyst')
    """)


def downgrade() -> None:
    op.execute("DELETE FROM organisation_agents WHERE agent_code = 'financial_analyst'")
    op.execute("DROP TRIGGER IF EXISTS analyst_runs_immutable ON analyst_runs")
    op.execute("DROP FUNCTION IF EXISTS analyst_runs_immutable()")
    op.drop_index('uq_analyst_runs_occurrence', table_name='analyst_runs', postgresql_where=sa.text('schedule_id IS NOT NULL'))
    op.drop_index(op.f('ix_analyst_runs_organisation_id'), table_name='analyst_runs')
    op.drop_index('ix_analyst_runs_org_created', table_name='analyst_runs')
    op.drop_table('analyst_runs')
    op.drop_index(op.f('ix_analyst_uploads_organisation_id'), table_name='analyst_uploads')
    op.drop_index('ix_analyst_uploads_org_created', table_name='analyst_uploads')
    op.drop_table('analyst_uploads')
    op.drop_index(op.f('ix_analyst_settings_organisation_id'), table_name='analyst_settings')
    op.drop_table('analyst_settings')
    op.drop_index(op.f('ix_analyst_schedules_organisation_id'), table_name='analyst_schedules')
    op.drop_index('ix_analyst_schedules_due', table_name='analyst_schedules')
    op.drop_table('analyst_schedules')
