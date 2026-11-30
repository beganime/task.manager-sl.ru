"""CRM lead distribution and Telegram group binding.

Revision ID: 20261108_0004
Revises: 20261106_0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261108_0004"
down_revision: str | None = "20261106_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "telegram_lead_channels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(40), nullable=False, unique=True),
        sa.Column("chat_id", sa.String(64), nullable=False),
        sa.Column("message_thread_id", sa.Integer(), nullable=True),
        sa.Column("configured_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_telegram_lead_channels_source", "telegram_lead_channels", ["source"], unique=True)
    op.create_index("ix_telegram_lead_channels_configured_by_id", "telegram_lead_channels", ["configured_by_id"])
    op.create_table(
        "external_leads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("external_id", sa.String(80), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(80), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("direction", sa.String(100), nullable=False),
        sa.Column("crm_url", sa.String(1000), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("claimed_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id"), nullable=True, unique=True),
        sa.Column("group_chat_id", sa.String(64), nullable=True),
        sa.Column("group_message_id", sa.Integer(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("source", "external_id"),
    )
    op.create_index("ix_external_leads_source", "external_leads", ["source"])
    op.create_index("ix_external_leads_external_id", "external_leads", ["external_id"])
    op.create_index("ix_external_leads_status", "external_leads", ["status"])
    op.create_index("ix_external_leads_claimed_by_id", "external_leads", ["claimed_by_id"])


def downgrade() -> None:
    op.drop_table("external_leads")
    op.drop_table("telegram_lead_channels")
