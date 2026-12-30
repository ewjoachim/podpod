"""replace follow/browse with a pivot date

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-29 20:00:00
"""

import collections.abc

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | collections.abc.Sequence[str] | None = None
depends_on: str | collections.abc.Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE subscription SET listen_from = subscribed_at WHERE mode = 'browse'")
    with op.batch_alter_table("subscription", schema=None) as batch_op:
        batch_op.drop_constraint(op.f("ck_subscription_mode"), type_="check")
        batch_op.drop_constraint(op.f("ck_subscription_sort_order"), type_="check")
        batch_op.drop_column("mode")
        batch_op.drop_column("sort_order")
        batch_op.alter_column("listen_from", new_column_name="pivot_at")
        batch_op.add_column(sa.Column("oldest_at", sa.String(length=32), nullable=True))


def downgrade() -> None:
    """Every subscription comes back as follow: which ones were browse isn't recorded."""
    with op.batch_alter_table("subscription", schema=None) as batch_op:
        batch_op.drop_column("oldest_at")
        batch_op.alter_column("pivot_at", new_column_name="listen_from")
        batch_op.add_column(sa.Column("mode", sa.String(), nullable=False, server_default="follow"))
        batch_op.add_column(sa.Column("sort_order", sa.String(), nullable=True))
        batch_op.create_check_constraint(op.f("ck_subscription_mode"), "mode IN ('follow', 'browse')")
        batch_op.create_check_constraint(
            op.f("ck_subscription_sort_order"),
            "sort_order IS NULL OR sort_order IN ('oldest_first', 'newest_first')",
        )
    with op.batch_alter_table("subscription", schema=None) as batch_op:
        batch_op.alter_column("mode", server_default=None)
