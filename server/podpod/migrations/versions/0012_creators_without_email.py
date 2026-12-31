"""read the feeds whose creator was saved with an email again

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-31 15:00:00
"""

import collections.abc

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None


def upgrade() -> None:
    # Without these, the server sends the whole feed again even if nothing changed.
    op.execute("UPDATE feed SET etag = NULL, last_modified = NULL WHERE author LIKE '%@%'")


def downgrade() -> None:
    pass
