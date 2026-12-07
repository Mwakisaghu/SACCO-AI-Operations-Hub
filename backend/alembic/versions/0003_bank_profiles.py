"""bank profiles statement metadata gl codes

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-04 19:27:03.292444
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('bank_profiles',
    sa.Column('code', sa.String(length=50), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('bank_code', sa.String(length=20), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('validation_status', sa.String(length=20), nullable=False),
    sa.Column('is_current', sa.Boolean(), nullable=False),
    sa.Column('definition', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_bank_profiles')),
    sa.UniqueConstraint('code', 'version', name=op.f('uq_bank_profiles_code_version'))
    )
    op.add_column('bank_statements', sa.Column('source_format', sa.String(length=20), nullable=True))
    op.add_column('bank_statements', sa.Column('bank_profile_code', sa.String(length=50), nullable=True))
    op.add_column('bank_statements', sa.Column('bank_profile_version', sa.Integer(), nullable=True))
    op.add_column('bank_statements', sa.Column('statement_reference', sa.String(length=100), nullable=True))
    op.add_column('cashbook_accounts', sa.Column('external_codes', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False))


def downgrade() -> None:
    op.drop_column('cashbook_accounts', 'external_codes')
    op.drop_column('bank_statements', 'statement_reference')
    op.drop_column('bank_statements', 'bank_profile_version')
    op.drop_column('bank_statements', 'bank_profile_code')
    op.drop_column('bank_statements', 'source_format')
    op.drop_table('bank_profiles')
