"""filters are an object

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-31 02:00:00
"""

import collections.abc

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE subscription SET filters_json = '{}'")


def downgrade() -> None:
    op.execute("UPDATE subscription SET filters_json = '[]'")
