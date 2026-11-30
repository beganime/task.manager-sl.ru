"""Deduplicate quick Telegram tasks."""
from alembic import op
import sqlalchemy as sa

revision = "20261130_0011"
down_revision = "20261120_0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("telegram_task_receipts", sa.Column("update_id", sa.Integer(), primary_key=True))


def downgrade():
    op.drop_table("telegram_task_receipts")
