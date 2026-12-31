"""a podcast's categories

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-31 16:00:00
"""

import collections.abc

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("feed", sa.Column("categories", sa.JSON(), nullable=True))
    op.create_table(
        "category",
        sa.Column("name", sa.String(), primary_key=True),
        sa.Column("french", sa.String(), nullable=True),
    )
    # Read every feed again to fill it in.
    op.execute("UPDATE feed SET etag = NULL, last_modified = NULL")


def downgrade() -> None:
    op.drop_table("category")
    op.drop_column("feed", "categories")
