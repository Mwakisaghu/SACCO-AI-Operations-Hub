"""Phase 6: AI assistance. Questions and conversations on ai_analyses, staleness fingerprint, usage index.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-07

Additive only. Existing analyses keep working: their new columns are empty.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_analyses", sa.Column("question", sa.Text(), nullable=True))
    op.add_column("ai_analyses", sa.Column("thread_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("ai_analyses", sa.Column("subject_fingerprint", sa.String(64), nullable=True))
    op.create_index("ix_ai_analyses_thread", "ai_analyses", ["organisation_id", "thread_id"])
    op.create_index("ix_ai_analyses_org_created", "ai_analyses", ["organisation_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_ai_analyses_org_created", table_name="ai_analyses")
    op.drop_index("ix_ai_analyses_thread", table_name="ai_analyses")
    op.drop_column("ai_analyses", "subject_fingerprint")
    op.drop_column("ai_analyses", "thread_id")
    op.drop_column("ai_analyses", "question")
