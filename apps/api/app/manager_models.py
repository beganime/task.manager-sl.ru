"""Explicit ManagerSL identities and idempotent task handoffs."""
from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base


class ManagerIdentity(Base):
    __tablename__ = 'manager_identities'
    manager_id: Mapped[int] = mapped_column(primary_key=True)
    task_user_id: Mapped[int] = mapped_column(ForeignKey('users.id'), unique=True)


class ManagerTaskReceipt(Base):
    __tablename__ = 'manager_task_receipts'
    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    payload_hash: Mapped[str] = mapped_column(String(64))
    task_id: Mapped[int] = mapped_column(ForeignKey('tasks.id'), unique=True)


class ManagerPersonalProject(Base):
    __tablename__ = 'manager_personal_projects'
    __table_args__ = (UniqueConstraint('actor_id', 'assignee_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey('users.id'))
    assignee_id: Mapped[int] = mapped_column(ForeignKey('users.id'))
    project_id: Mapped[int] = mapped_column(ForeignKey('projects.id'), unique=True)
