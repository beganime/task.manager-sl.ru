"""Organizations, notification delivery log, recurring task templates.

Revision ID: 20261119_0009
Revises: 20261114_0008
Create Date: 2026-11-19

Мультитенантность: таблица organizations, organization_id у users/projects,
флаг is_superadmin. Журнал доставки уведомлений (notification_deliveries).
Шаблоны повторяющихся задач (recurring_task_templates).
Существующие данные переносятся в компанию «Students Life».
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261119_0009"
down_revision: str | None = "20261114_0008"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

# Тема Students Life — текущая палитра приложения, менять её нельзя.
SL_PRIMARY = "#F07A2B"
SL_BACKGROUND = "#F7F4F0"
SL_SURFACE = "#FFFFFF"
SL_TEXT = "#231A15"


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    op.create_table(
        "organizations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False, unique=True),
        sa.Column("primary_color", sa.String(9), nullable=False, server_default=SL_PRIMARY),
        sa.Column("background_color", sa.String(9), nullable=False, server_default=SL_BACKGROUND),
        sa.Column("surface_color", sa.String(9), nullable=False, server_default=SL_SURFACE),
        sa.Column("text_color", sa.String(9), nullable=False, server_default=SL_TEXT),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_organizations_name", "organizations", ["name"], unique=True)

    op.add_column("users", sa.Column("organization_id", sa.Integer(), nullable=True))
    op.add_column(
        "users",
        sa.Column("is_superadmin", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("projects", sa.Column("organization_id", sa.Integer(), nullable=True))
    op.create_index("ix_users_organization_id", "users", ["organization_id"])
    op.create_index("ix_projects_organization_id", "projects", ["organization_id"])
    if not is_sqlite:
        op.create_foreign_key(
            "fk_users_organization", "users", "organizations", ["organization_id"], ["id"]
        )
        op.create_foreign_key(
            "fk_projects_organization", "projects", "organizations", ["organization_id"], ["id"]
        )

    # Переносим существующие данные в компанию Students Life.
    now = sa.text("CURRENT_TIMESTAMP")
    op.execute(
        sa.text(
            "INSERT INTO organizations (name, primary_color, background_color, surface_color,"
            " text_color, is_active, created_at) VALUES (:name, :p, :b, :s, :t, true, "
            + str(now)
            + ")"
        ).bindparams(name="Students Life", p=SL_PRIMARY, b=SL_BACKGROUND, s=SL_SURFACE, t=SL_TEXT)
    )
    org_id = bind.execute(sa.text("SELECT id FROM organizations WHERE name = 'Students Life'")).scalar()
    if org_id is not None:
        op.execute(sa.text("UPDATE users SET organization_id = :org").bindparams(org=org_id))
        # Корневые проекты — по компании владельца, подпроекты — по компании корня.
        op.execute(
            sa.text(
                "UPDATE projects SET organization_id = "
                "(SELECT organization_id FROM users WHERE users.id = projects.owner_id)"
            )
        )
        op.execute(
            sa.text(
                "UPDATE projects SET organization_id = "
                "(SELECT p2.organization_id FROM projects p2 WHERE p2.id = projects.parent_id) "
                "WHERE parent_id IS NOT NULL"
            )
        )
        # Двухуровневые подпроекты: если родитель сам подпроект — берём компанию его корня.
        op.execute(
            sa.text(
                "UPDATE projects SET organization_id = ("
                "SELECT p3.organization_id FROM projects p2 "
                "JOIN projects p3 ON p3.id = p2.parent_id "
                "WHERE p2.id = projects.parent_id) "
                "WHERE parent_id IS NOT NULL AND organization_id IS NULL"
            )
        )
        # Платформенными администраторами становятся текущие руководители.
        # Роль хранится как enum-имя в верхнем регистре (LEADER).
        op.execute(
            sa.text("UPDATE users SET is_superadmin = true WHERE UPPER(role::text) = 'LEADER'")
        )

    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("notification_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("detail", sa.String(500), nullable=False, server_default=""),
        sa.Column("title", sa.String(240), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_notification_deliveries_notification_id",
        "notification_deliveries",
        ["notification_id"],
    )
    op.create_index("ix_notification_deliveries_user_id", "notification_deliveries", ["user_id"])
    op.create_index("ix_notification_deliveries_status", "notification_deliveries", ["status"])
    op.create_index(
        "ix_notification_deliveries_created", "notification_deliveries", ["created_at"]
    )
    if not is_sqlite:
        op.create_foreign_key(
            "fk_deliveries_notification",
            "notification_deliveries",
            "notifications",
            ["notification_id"],
            ["id"],
        )
        op.create_foreign_key(
            "fk_deliveries_user", "notification_deliveries", "users", ["user_id"], ["id"]
        )

    op.create_table(
        "recurring_task_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("creator_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("priority", sa.String(20), nullable=False, server_default="medium"),
        sa.Column("assignee_ids", sa.JSON(), nullable=False),
        sa.Column("estimate_minutes", sa.Integer(), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("interval", sa.String(16), nullable=False, server_default="weekly"),
        sa.Column("next_run_at", sa.DateTime(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_recurring_task_templates_project_id", "recurring_task_templates", ["project_id"]
    )
    op.create_index(
        "ix_recurring_task_templates_creator_id", "recurring_task_templates", ["creator_id"]
    )
    op.create_index(
        "ix_recurring_task_templates_next_run_at", "recurring_task_templates", ["next_run_at"]
    )
    if not is_sqlite:
        op.create_foreign_key(
            "fk_recurring_project", "recurring_task_templates", "projects", ["project_id"], ["id"]
        )
        op.create_foreign_key(
            "fk_recurring_creator", "recurring_task_templates", "users", ["creator_id"], ["id"]
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    op.drop_table("recurring_task_templates")
    op.drop_table("notification_deliveries")

    op.drop_index("ix_projects_organization_id", table_name="projects")
    op.drop_index("ix_users_organization_id", table_name="users")
    if not is_sqlite:
        op.drop_constraint("fk_projects_organization", "projects", type_="foreignkey")
        op.drop_constraint("fk_users_organization", "users", type_="foreignkey")
    op.drop_column("projects", "organization_id")
    op.drop_column("users", "is_superadmin")
    op.drop_column("users", "organization_id")
    op.drop_index("ix_organizations_name", table_name="organizations")
    op.drop_table("organizations")
