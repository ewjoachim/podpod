"""read every feed again: the creator's name could be wrong

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-31 15:00:00
"""

import collections.abc

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None


def upgrade() -> None:
    # Without these, the server sends the whole feed again even if nothing changed.
    op.execute("UPDATE feed SET etag = NULL, last_modified = NULL")


def downgrade() -> None:
    pass
