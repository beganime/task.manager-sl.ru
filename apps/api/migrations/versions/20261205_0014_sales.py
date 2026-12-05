"""Offline company sales and seat limits."""
from alembic import op
import sqlalchemy as sa

revision = "20261205_0014"
down_revision = "20261202_0013"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    owner = connection.execute(sa.text(
        "SELECT id FROM users WHERE lower(email) = :email AND is_active AND (is_superadmin OR role = 'SUPERADMIN')"
    ), {"email": "begenchyagmurow2008@gmail.com"}).scalar_one_or_none()
    if owner is not None:
        for predicate, assignment in [
            ("role = 'SUPERADMIN'", "role = 'ADMIN', is_superadmin = false"),
            ("is_superadmin", "is_superadmin = false"),
        ]:
            connection.execute(sa.text(
                f"UPDATE users SET {assignment}, token_version = token_version + 1 "
                f"WHERE id <> :owner AND {predicate}"
            ), {"owner": owner})
    op.execute("CREATE UNIQUE INDEX ux_users_single_platform_owner ON users ((1)) WHERE is_superadmin OR role = 'SUPERADMIN'")
    op.add_column("organizations", sa.Column("seat_limit", sa.Integer()))
    op.create_table("purchase_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company", sa.String(160), nullable=False),
        sa.Column("contact", sa.String(160), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("seats", sa.Integer(), nullable=False),
        sa.Column("contract", sa.String(120), unique=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_index("ux_users_single_platform_owner", table_name="users")
    op.drop_table("purchase_requests")
    op.drop_column("organizations", "seat_limit")
