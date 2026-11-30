"""Роль superadmin (суперадминистратор платформы).

Revision ID: 20261120_0010
Revises: 20261119_0009
Create Date: 2026-11-20

Управление компаниями переносится с флага is_superadmin на отдельную роль.
Владельцем платформы становится аккаунт admin@manager-sl.ru; остальные
руководители остаются руководителями своих компаний без доступа к
управлению компаниями.
"""

import sqlalchemy as sa
from alembic import op

revision = "20261120_0010"
down_revision = "20261119_0009"
branch_labels = None
depends_on = None

PLATFORM_OWNER_EMAIL = "admin@manager-sl.ru"


def upgrade() -> None:
    # Роль хранится как varchar, отдельный enum-тип не требуется.
    op.execute(
        sa.text(
            "UPDATE users SET role = 'SUPERADMIN' "
            "WHERE is_superadmin AND lower(email) = :email"
        ).bindparams(email=PLATFORM_OWNER_EMAIL)
    )
    op.execute(
        sa.text(
            "UPDATE users SET is_superadmin = false "
            "WHERE is_superadmin AND lower(email) <> :email"
        ).bindparams(email=PLATFORM_OWNER_EMAIL)
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE users SET role = 'LEADER', is_superadmin = true "
            "WHERE role = 'SUPERADMIN'"
        )
    )
