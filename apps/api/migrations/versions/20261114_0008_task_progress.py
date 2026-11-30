"""Personal task progress counters.

Revision ID: 20261114_0008
Revises: 20261110_0007
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261114_0008"
down_revision: str | None = "20261110_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "task_progress",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "task_id",
            sa.Integer(),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("task_id", "user_id", name="uq_task_progress_task_user"),
    )
    op.create_index("ix_task_progress_task_id", "task_progress", ["task_id"])
    op.create_index("ix_task_progress_user_id", "task_progress", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_task_progress_user_id", table_name="task_progress")
    op.drop_index("ix_task_progress_task_id", table_name="task_progress")
    op.drop_table("task_progress")
