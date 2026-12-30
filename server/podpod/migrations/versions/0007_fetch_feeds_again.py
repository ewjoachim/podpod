"""fetch every feed again, to decode the titles

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-31 01:30:00
"""

import collections.abc

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE feed SET etag = NULL, last_modified = NULL")


def downgrade() -> None:
    pass
