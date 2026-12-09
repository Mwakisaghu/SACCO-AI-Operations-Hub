"""Placeholder for revision 0011 (no change).

Revision 0011 was used by an earlier, unreleased version of the financial analyst (inside Financial Reporting, with
fa_* tables). Databases that applied it keep the revision number; revision 0012 removes those tables and creates
the independent Financial Analyst's. On a new database this revision does nothing.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-09
"""
from collections.abc import Sequence

revision: str = '0011'
down_revision: str | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
