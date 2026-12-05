"""Optional staff roles and company cash ledger."""

import sqlalchemy as sa
from alembic import op

revision = "20261205_0015"
down_revision = "20261205_0014"
branch_labels = None
depends_on = None


def upgrade():
    roles = op.create_table(
        "company_job_roles",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("organization_id", sa.Integer, sa.ForeignKey("organizations.id")),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("name_key", sa.String(160), nullable=False),
        sa.Column("view_ledger", sa.Boolean, nullable=False),
        sa.Column("post_income", sa.Boolean, nullable=False),
        sa.Column("post_expense", sa.Boolean, nullable=False),
        sa.UniqueConstraint("organization_id", "name_key"),
    )
    for name, view, income, expense in [
        ("Бухгалтер", True, True, True),
        ("Кадровики", False, False, False),
        ("Менеджеры по продажам", False, True, False),
        ("Операторы", False, False, False),
    ]:
        op.bulk_insert(
            roles,
            [
                {
                    "name": name,
                    "name_key": name.casefold(),
                    "view_ledger": view,
                    "post_income": income,
                    "post_expense": expense,
                }
            ],
        )
    op.create_table(
        "staff_job_roles",
        sa.Column(
            "organization_id", sa.Integer, sa.ForeignKey("organizations.id"), primary_key=True
        ),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("role_id", sa.Integer, sa.ForeignKey("company_job_roles.id"), primary_key=True),
    )
    op.create_table(
        "company_ledger",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("organization_id", sa.Integer, sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("author_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("author_name", sa.String(160), nullable=False),
        sa.Column("request_key", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("amount_minor", sa.BigInteger, nullable=False),
        sa.Column("business_date", sa.Date, nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("note", sa.String(500), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True)),
        sa.Column("voided_by_id", sa.Integer, sa.ForeignKey("users.id")),
        sa.Column("voided_by_name", sa.String(160)),
        sa.Column("void_reason", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "author_id", "request_key"),
        sa.CheckConstraint("amount_minor > 0"),
        sa.CheckConstraint("kind IN ('income','expense')"),
    )
    op.create_index("ix_company_ledger_org_id", "company_ledger", ["organization_id", "id"])


def downgrade():
    op.drop_table("company_ledger")
    op.drop_table("staff_job_roles")
    op.drop_table("company_job_roles")
