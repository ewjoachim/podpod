"""an image for each episode

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-31 12:00:00
"""

import collections.abc

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("episode", sa.Column("image_url", sa.String(), nullable=True))
    # Fetch every feed again, for the images and the longer descriptions.
    op.execute("UPDATE feed SET etag = NULL, last_modified = NULL")


def downgrade() -> None:
    op.drop_column("episode", "image_url")
