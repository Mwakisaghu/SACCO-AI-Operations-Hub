"""Platform update v0.5: two roles (Member, Administrator), no approval permissions, ai_analyses.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-07

Roles: the four finance roles (finance_officer, accountant, finance_supervisor, internal_auditor)
are merged into `member`. Administrators stay administrators. Permissions are granted here too, so
the application works even before `python -m app.cli sync-reference-data` runs, which keeps them
in line with the code afterwards.

Downgrade recreates the old roles and gives every member the `accountant` role: which finance
role each person held before cannot be recovered.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

OLD_ROLES = {
    "finance_officer": "Finance Officer",
    "accountant": "Accountant",
    "finance_supervisor": "Finance Supervisor",
    "internal_auditor": "Internal Auditor",
}
ADMIN_ONLY = ("org.manage", "user.manage", "agent.manage", "settings.manage")
REMOVED_PERMISSIONS = ("bank_reconciliation.submit", "bank_reconciliation.approve")


def upgrade() -> None:
    # --- roles ---------------------------------------------------------------------------------
    op.execute("""
        INSERT INTO roles (id, code, name, is_system, created_at, updated_at)
        VALUES (gen_random_uuid(), 'member', 'Member', true, now(), now())
        ON CONFLICT (code) DO NOTHING
    """)
    old = ", ".join(f"'{c}'" for c in OLD_ROLES)
    op.execute(f"""
        UPDATE user_organisations SET role_id = (SELECT id FROM roles WHERE code = 'member'), updated_at = now()
        WHERE role_id IN (SELECT id FROM roles WHERE code IN ({old}))
    """)
    op.execute(f"DELETE FROM roles WHERE code IN ({old})")  # role_permissions cascade

    removed = ", ".join(f"'{p}'" for p in REMOVED_PERMISSIONS)
    op.execute(f"DELETE FROM permissions WHERE code IN ({removed})")

    admin_only = ", ".join(f"'{p}'" for p in ADMIN_ONLY)
    op.execute("""
        DELETE FROM role_permissions WHERE role_id IN (SELECT id FROM roles WHERE code IN ('member', 'administrator'))
    """)
    op.execute(f"""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
        WHERE r.code = 'administrator' OR (r.code = 'member' AND p.code NOT IN ({admin_only}))
    """)

    # --- ai_analyses -----------------------------------------------------------------------------
    op.create_table(
        "ai_analyses",
        sa.Column("organisation_id", sa.UUID(), nullable=False),
        sa.Column("agent_code", sa.String(length=64), nullable=False),
        sa.Column("task_code", sa.String(length=64), nullable=False),
        sa.Column("subject_type", sa.String(length=64), nullable=False),
        sa.Column("subject_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("context", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("context_sha256", sa.String(length=64), nullable=False),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("warnings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_ai_analyses_created_by_users"),
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"],
                                name=op.f("fk_ai_analyses_organisation_id_organisations"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_analyses")),
    )
    op.create_index("ix_ai_analyses_subject", "ai_analyses", ["organisation_id", "subject_type", "subject_id"])
    op.create_index(op.f("ix_ai_analyses_organisation_id"), "ai_analyses", ["organisation_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_ai_analyses_organisation_id"), table_name="ai_analyses")
    op.drop_index("ix_ai_analyses_subject", table_name="ai_analyses")
    op.drop_table("ai_analyses")

    for code, name in OLD_ROLES.items():
        op.execute(f"""
            INSERT INTO roles (id, code, name, is_system, created_at, updated_at)
            VALUES (gen_random_uuid(), '{code}', '{name}', true, now(), now()) ON CONFLICT (code) DO NOTHING
        """)
    op.execute("""
        UPDATE user_organisations SET role_id = (SELECT id FROM roles WHERE code = 'accountant'), updated_at = now()
        WHERE role_id = (SELECT id FROM roles WHERE code = 'member')
    """)
    op.execute("DELETE FROM roles WHERE code = 'member'")
    # Permissions for the recreated roles are restored by the previous version's sync-reference-data.
