"""Financial Analyst: organisation edits of the instructions and skills (append-only versions). Additive only.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-09
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0013'
down_revision: str | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('analyst_content_versions',
    sa.Column('key', sa.String(length=80), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('content', sa.Text(), nullable=True),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('action', sa.String(length=20), nullable=False),
    sa.Column('note', sa.String(length=300), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organisation_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_analyst_content_versions_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_analyst_content_versions_organisation_id_organisations'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analyst_content_versions')),
    sa.UniqueConstraint('organisation_id', 'key', 'version', name=op.f('uq_analyst_content_versions_organisation_id_key_version'))
    )
    op.create_index('ix_analyst_content_org_key', 'analyst_content_versions', ['organisation_id', 'key', 'version'], unique=False)
    op.create_index(op.f('ix_analyst_content_versions_organisation_id'), 'analyst_content_versions', ['organisation_id'], unique=False)


    op.execute("""
        CREATE FUNCTION analyst_content_versions_immutable() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'analyst_content_versions rows cannot be changed or deleted';
        END $$ LANGUAGE plpgsql;
        CREATE TRIGGER analyst_content_versions_immutable BEFORE UPDATE OR DELETE ON analyst_content_versions
          FOR EACH ROW EXECUTE FUNCTION analyst_content_versions_immutable();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS analyst_content_versions_immutable ON analyst_content_versions")
    op.execute("DROP FUNCTION IF EXISTS analyst_content_versions_immutable()")
    op.drop_index(op.f('ix_analyst_content_versions_organisation_id'), table_name='analyst_content_versions')
    op.drop_index('ix_analyst_content_org_key', table_name='analyst_content_versions')
    op.drop_table('analyst_content_versions')
