"""Landing tester applications.

Revision ID: 20261108_0005
Revises: 20261108_0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261108_0005"
down_revision: str | None = "20261108_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tester_applications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("country", sa.String(100), nullable=False),
        sa.Column("city", sa.String(120), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("locale", sa.String(5), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tester_applications_full_name", "tester_applications", ["full_name"])
    op.create_index("ix_tester_applications_email", "tester_applications", ["email"])
    op.create_index("ix_tester_applications_status", "tester_applications", ["status"])
    op.create_index("ix_tester_applications_created_at", "tester_applications", ["created_at"])


def downgrade() -> None:
    op.drop_table("tester_applications")
