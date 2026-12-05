"""Explicit ManagerSL account links and idempotent handoffs."""
from alembic import op
import sqlalchemy as sa

revision = '20261202_0013'
down_revision = '20261130_0012'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('manager_identities',
        sa.Column('manager_id', sa.Integer(), primary_key=True),
        sa.Column('task_user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False, unique=True))
    op.create_table('manager_task_receipts',
        sa.Column('request_id', sa.String(36), primary_key=True),
        sa.Column('payload_hash', sa.String(64), nullable=False),
        sa.Column('task_id', sa.Integer(), sa.ForeignKey('tasks.id'), nullable=False, unique=True))
    op.create_table('manager_personal_projects',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('assignee_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('project_id', sa.Integer(), sa.ForeignKey('projects.id'), nullable=False, unique=True),
        sa.UniqueConstraint('actor_id', 'assignee_id'))


def downgrade():
    op.drop_table('manager_personal_projects')
    op.drop_table('manager_task_receipts')
    op.drop_table('manager_identities')
