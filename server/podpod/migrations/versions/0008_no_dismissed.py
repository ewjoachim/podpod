"""dismissed episodes are played ones

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-31 01:45:00
"""

import collections.abc

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None

NAME = "ck_episode_state_status"


def upgrade() -> None:
    op.execute(
        "UPDATE episode_state SET status = 'played', status_source = 'manual' WHERE status = 'dismissed'"
    )
    with op.batch_alter_table("episode_state", schema=None) as batch_op:
        batch_op.drop_constraint(op.f(NAME), type_="check")
        batch_op.create_check_constraint(op.f(NAME), "status IN ('played')")


def downgrade() -> None:
    """Which ones were dismissed isn't recorded."""
    with op.batch_alter_table("episode_state", schema=None) as batch_op:
        batch_op.drop_constraint(op.f(NAME), type_="check")
        batch_op.create_check_constraint(op.f(NAME), "status IN ('played', 'dismissed')")
