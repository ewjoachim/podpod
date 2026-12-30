"""per-user episode state

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-29 21:00:00
"""

import collections.abc

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "episode_state",
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("episode_id", sa.String(), nullable=False),
        sa.Column("position_s", sa.Double(), nullable=False),
        sa.Column("position_at", sa.String(length=32), nullable=True),
        sa.Column("listened_s", sa.Double(), nullable=False),
        sa.Column("last_played_at", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("status_source", sa.String(), nullable=True),
        sa.Column("status_at", sa.String(length=32), nullable=True),
        sa.CheckConstraint("status IN ('played', 'dismissed')", name=op.f("ck_episode_state_status")),
        sa.CheckConstraint(
            "status_source IN ('completed', 'manual')", name=op.f("ck_episode_state_status_source")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name=op.f("fk_episode_state_user_id_user"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["episode_id"],
            ["episode.id"],
            name=op.f("fk_episode_state_episode_id_episode"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "episode_id", name=op.f("pk_episode_state")),
    )
    op.create_index(op.f("ix_episode_state_episode_id"), "episode_state", ["episode_id"])


def downgrade() -> None:
    op.drop_table("episode_state")
