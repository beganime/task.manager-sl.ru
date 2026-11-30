"""Subprojects, presence, project chat, avatars.

Revision ID: 20261110_0007
Revises: 20261109_0006
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261110_0007"
down_revision: str | None = "20261109_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _fk_supported() -> bool:
    # SQLite не умеет ALTER TABLE ADD CONSTRAINT — там миграция идёт без FK
    # (локальная разработка всё равно обновляется через create_all).
    return op.get_bind().dialect.name != "sqlite"


def upgrade() -> None:
    # Подпроекты (до 2 уровней вложенности), участники наследуются от корня.
    op.add_column("projects", sa.Column("parent_id", sa.Integer(), nullable=True))
    if _fk_supported():
        op.create_foreign_key(
            "fk_projects_parent_id", "projects", "projects", ["parent_id"], ["id"]
        )
    op.create_index("ix_projects_parent_id", "projects", ["parent_id"])

    # Активность пользователя, режим «без звука» для чата, аватарка.
    op.add_column("users", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_users_last_seen_at", "users", ["last_seen_at"])
    op.add_column(
        "users",
        sa.Column("chat_muted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("users", sa.Column("avatar_storage_name", sa.String(length=255), nullable=True))

    # Уведомления о сообщениях чата ссылаются на проект.
    op.add_column("notifications", sa.Column("project_id", sa.Integer(), nullable=True))
    if _fk_supported():
        op.create_foreign_key(
            "fk_notifications_project_id", "notifications", "projects", ["project_id"], ["id"]
        )

    # Чат основного проекта (только текст).
    op.create_table(
        "project_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_project_messages_project_id", "project_messages", ["project_id", "id"])
    op.create_index("ix_project_messages_author_id", "project_messages", ["author_id"])


def downgrade() -> None:
    op.drop_table("project_messages")
    if _fk_supported():
        op.drop_constraint("fk_notifications_project_id", "notifications", type_="foreignkey")
    op.drop_column("notifications", "project_id")
    op.drop_column("users", "avatar_storage_name")
    op.drop_column("users", "chat_muted")
    op.drop_index("ix_users_last_seen_at", table_name="users")
    op.drop_column("users", "last_seen_at")
    op.drop_index("ix_projects_parent_id", table_name="projects")
    if _fk_supported():
        op.drop_constraint("fk_projects_parent_id", "projects", type_="foreignkey")
    op.drop_column("projects", "parent_id")
