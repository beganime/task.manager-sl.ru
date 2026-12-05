"""Employee wallets, scheduled payroll and receipt confirmations."""

import sqlalchemy as sa
from alembic import op

revision = "20261205_0016"
down_revision = "20261205_0015"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "employee_wallets",
        sa.Column(
            "organization_id", sa.Integer, sa.ForeignKey("organizations.id"), primary_key=True
        ),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("balance_minor", sa.BigInteger, nullable=False),
        sa.CheckConstraint("balance_minor >= 0"),
    )
    op.create_table(
        "staff_payments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("organization_id", sa.Integer, sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("creator_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("recipient_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("recipient_name", sa.String(160), nullable=False),
        sa.Column("issuer_id", sa.Integer, sa.ForeignKey("users.id")),
        sa.Column("issuer_name", sa.String(160)),
        sa.Column("request_key", sa.String(80), nullable=False),
        sa.Column("amount_minor", sa.BigInteger, nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("method", sa.String(8), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("pay_day", sa.Date, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True)),
        sa.Column("disputed_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("closed_by", sa.Integer, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("organization_id", "creator_id", "request_key"),
        sa.CheckConstraint("amount_minor > 0"),
        sa.CheckConstraint("kind IN ('salary','advance','bonus','overtime','transfer')"),
        sa.CheckConstraint("method IN ('cash','card')"),
        sa.CheckConstraint(
            "status IN ('scheduled','pending','received','disputed','returned','cancelled')"
        ),
    )
    op.create_index(
        "ix_payment_recipient",
        "staff_payments",
        ["organization_id", "recipient_id", "status", "id"],
    )
    op.create_index("ix_payment_calendar", "staff_payments", ["organization_id", "pay_day", "kind"])
    active_pay = sa.text("kind IN ('salary','advance') AND status NOT IN ('cancelled','returned')")
    op.create_index(
        "ux_payroll_day",
        "staff_payments",
        ["organization_id", "recipient_id", "pay_day", "kind"],
        unique=True,
        postgresql_where=active_pay,
        sqlite_where=active_pay,
    )
    if op.get_bind().dialect.name == "sqlite":
        op.execute(
            "ALTER TABLE company_ledger ADD COLUMN payroll_id INTEGER REFERENCES staff_payments(id)"
        )
    else:
        op.add_column(
            "company_ledger",
            sa.Column(
                "payroll_id",
                sa.Integer,
                sa.ForeignKey("staff_payments.id", name="fk_ledger_payroll"),
            ),
        )
    op.create_index("uq_ledger_payroll", "company_ledger", ["payroll_id"], unique=True)


def downgrade():
    op.drop_index("uq_ledger_payroll", table_name="company_ledger")
    op.drop_column("company_ledger", "payroll_id")
    op.drop_table("staff_payments")
    op.drop_table("employee_wallets")
