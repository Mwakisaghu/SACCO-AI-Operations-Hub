"""Phase 7: generated reports (deliverables framework). Additive only.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-07
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "generated_reports",
        sa.Column("agent_code", sa.String(length=64), nullable=False),
        sa.Column("subject_type", sa.String(length=64), nullable=False),
        sa.Column("subject_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("file_name", sa.String(length=200), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=300), nullable=False),
        sa.Column("parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("organisation_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_generated_reports_created_by_users"),
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"],
                                name=op.f("fk_generated_reports_organisation_id_organisations"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_generated_reports")),
    )
    op.create_index("ix_generated_reports_subject", "generated_reports",
                    ["organisation_id", "subject_type", "subject_id"])
    op.create_index("ix_generated_reports_org_created", "generated_reports", ["organisation_id", "created_at"])
    op.create_index(op.f("ix_generated_reports_organisation_id"), "generated_reports", ["organisation_id"])
    # Immutable once written: the file and its checksum are evidence (D-088).
    op.execute("""
        CREATE FUNCTION generated_reports_immutable() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'generated_reports rows cannot be changed or deleted';
        END $$ LANGUAGE plpgsql;
        CREATE TRIGGER generated_reports_immutable BEFORE UPDATE OR DELETE ON generated_reports
          FOR EACH ROW EXECUTE FUNCTION generated_reports_immutable();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS generated_reports_immutable ON generated_reports")
    op.execute("DROP FUNCTION IF EXISTS generated_reports_immutable()")
    op.drop_table("generated_reports")
