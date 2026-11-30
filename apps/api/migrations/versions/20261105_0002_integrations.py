"""Integration API keys and Telegram subscriptions.

Revision ID: 20261105_0002
Revises: 20261104_0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261105_0002"
down_revision: str | None = "20261104_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "integration_keys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("key_prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_integration_keys_owner_id", "integration_keys", ["owner_id"])
    op.create_index("ix_integration_keys_key_prefix", "integration_keys", ["key_prefix"])
    op.create_index("ix_integration_keys_key_hash", "integration_keys", ["key_hash"], unique=True)
    op.create_table(
        "telegram_link_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, unique=True),
        sa.Column("code", sa.String(48), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_telegram_link_codes_user_id", "telegram_link_codes", ["user_id"], unique=True)
    op.create_index("ix_telegram_link_codes_code", "telegram_link_codes", ["code"], unique=True)
    op.create_table(
        "telegram_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, unique=True),
        sa.Column("chat_id", sa.String(64), nullable=False, unique=True),
        sa.Column("username", sa.String(64), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_telegram_subscriptions_user_id", "telegram_subscriptions", ["user_id"], unique=True)
    op.create_index("ix_telegram_subscriptions_chat_id", "telegram_subscriptions", ["chat_id"], unique=True)


def downgrade() -> None:
    op.drop_table("telegram_subscriptions")
    op.drop_table("telegram_link_codes")
    op.drop_table("integration_keys")
