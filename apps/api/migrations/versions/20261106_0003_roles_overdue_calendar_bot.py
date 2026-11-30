"""Chief manager, overdue accountability, calendar scopes and Telegram drafts.

Revision ID: 20261106_0003
Revises: 20261105_0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261106_0003"
down_revision: str | None = "20261105_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("overdue_reason", sa.Text(), nullable=True))
    op.add_column(
        "tasks", sa.Column("overdue_reason_updated_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "tasks", sa.Column("overdue_prompted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "events",
        sa.Column("scope", sa.String(20), server_default="personal", nullable=False),
    )
    op.execute("UPDATE events SET scope = 'project' WHERE project_id IS NOT NULL")
    op.create_index("ix_events_scope", "events", ["scope"])
    op.create_table(
        "telegram_drafts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, unique=True),
        sa.Column("chat_id", sa.String(64), nullable=False, unique=True),
        sa.Column("step", sa.String(40), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_telegram_drafts_user_id", "telegram_drafts", ["user_id"], unique=True)
    op.create_index("ix_telegram_drafts_chat_id", "telegram_drafts", ["chat_id"], unique=True)
    op.create_index("ix_telegram_drafts_expires_at", "telegram_drafts", ["expires_at"])


def downgrade() -> None:
    op.drop_table("telegram_drafts")
    op.drop_index("ix_events_scope", table_name="events")
    op.drop_column("events", "scope")
    op.drop_column("tasks", "overdue_prompted_at")
    op.drop_column("tasks", "overdue_reason_updated_at")
    op.drop_column("tasks", "overdue_reason")
