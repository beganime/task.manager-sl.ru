from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models import UTCDateTime, utcnow


class JobRole(Base):
    __tablename__ = "company_job_roles"
    __table_args__ = (UniqueConstraint("organization_id", "name_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(80))
    name_key: Mapped[str] = mapped_column(String(160))
    view_ledger: Mapped[bool]
    post_income: Mapped[bool]
    post_expense: Mapped[bool]


@event.listens_for(JobRole.__table__, "after_create")
def seed_fixed_roles(table, connection, **kwargs):
    for name, view, income, expense in [
        ("Бухгалтер", True, True, True),
        ("Кадровики", False, False, False),
        ("Менеджеры по продажам", False, True, False),
        ("Операторы", False, False, False),
    ]:
        connection.execute(
            table.insert().values(
                name=name,
                name_key=name.casefold(),
                view_ledger=view,
                post_income=income,
                post_expense=expense,
            )
        )


class StaffRole(Base):
    __tablename__ = "staff_job_roles"
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("company_job_roles.id"), primary_key=True)


class LedgerEntry(Base):
    __tablename__ = "company_ledger"
    __table_args__ = (
        UniqueConstraint("organization_id", "author_id", "request_key"),
        CheckConstraint("amount_minor > 0"),
        CheckConstraint("kind IN ('income','expense')"),
        Index("ix_company_ledger_org_id", "organization_id", "id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    author_name: Mapped[str] = mapped_column(String(160))
    request_key: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(8))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    business_date: Mapped[date]
    category: Mapped[str] = mapped_column(String(80))
    note: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    voided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    voided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    voided_by_name: Mapped[str | None] = mapped_column(String(160))
    void_reason: Mapped[str | None] = mapped_column(String(500))
