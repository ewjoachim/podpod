"""no more age limit: what it hid is marked as played

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-31 00:30:00
"""

import collections.abc
import datetime as dt

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None

# Unfinished episodes and those asked for were never hidden.
MARK_HIDDEN = """
INSERT INTO episode_state (user_id, episode_id, position_s, listened_s, status, status_source, status_at)
SELECT s.user_id, e.id, 0, 0, 'played', 'manual', :now
FROM subscription s
JOIN episode e ON e.feed_id = s.feed_id
LEFT JOIN episode_state st ON st.user_id = s.user_id AND st.episode_id = e.id
WHERE e.pub_date < s.oldest_at AND e.pub_date < s.pivot_at
  AND st.status IS NULL AND st.play_next_at IS NULL
  AND (st.last_played_at IS NULL OR st.listened_s < 30)
ON CONFLICT (user_id, episode_id) DO UPDATE
SET status = excluded.status, status_source = excluded.status_source, status_at = excluded.status_at
"""


def upgrade() -> None:
    now = dt.datetime.now(dt.UTC).isoformat(timespec="microseconds")
    op.get_bind().execute(sa.text(MARK_HIDDEN), {"now": now})
    op.drop_column("subscription", "oldest_at")


def downgrade() -> None:
    """The limits aren't recorded: what they hid stays marked as played."""
    op.add_column("subscription", sa.Column("oldest_at", sa.String(length=32), nullable=True))
