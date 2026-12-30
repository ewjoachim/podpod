"""episodes to play next

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-30 23:30:00
"""

import collections.abc

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("episode_state", sa.Column("play_next_at", sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_column("episode_state", "play_next_at")
