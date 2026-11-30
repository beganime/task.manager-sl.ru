"""Personal task folders; never change project visibility."""

import sqlalchemy as sa
from alembic import op

revision = "20261130_0012"
down_revision = "20261130_0011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "task_folders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
    )
    op.create_index("ix_task_folders_user_id", "task_folders", ["user_id"])
    op.create_table(
        "task_folder_items",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id"), primary_key=True),
        sa.Column("folder_id", sa.Integer(), sa.ForeignKey("task_folders.id"), nullable=False),
    )
    op.create_index("ix_task_folder_items_folder_id", "task_folder_items", ["folder_id"])


def downgrade():
    op.drop_table("task_folder_items")
    op.drop_table("task_folders")
