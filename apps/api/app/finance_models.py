from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    event,
    text,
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
    payroll_id: Mapped[int | None] = mapped_column(ForeignKey("staff_payments.id"), unique=True)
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


class EmployeeWallet(Base):
    __tablename__ = "employee_wallets"
    __table_args__ = (CheckConstraint("balance_minor >= 0"),)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    balance_minor: Mapped[int] = mapped_column(BigInteger)


class StaffPayment(Base):
    __tablename__ = "staff_payments"
    __table_args__ = (
        UniqueConstraint("organization_id", "creator_id", "request_key"),
        CheckConstraint("amount_minor > 0"),
        CheckConstraint("kind IN ('salary','advance','bonus','overtime','transfer')"),
        CheckConstraint("method IN ('cash','card')"),
        CheckConstraint(
            "status IN ('scheduled','pending','received','disputed','returned','cancelled')"
        ),
        Index("ix_payment_recipient", "organization_id", "recipient_id", "status", "id"),
        Index(
            "ux_payroll_day",
            "organization_id",
            "recipient_id",
            "pay_day",
            "kind",
            unique=True,
            sqlite_where=text(
                "kind IN ('salary','advance') AND status NOT IN ('cancelled','returned')"
            ),
            postgresql_where=text(
                "kind IN ('salary','advance') AND status NOT IN ('cancelled','returned')"
            ),
        ),
        Index("ix_payment_calendar", "organization_id", "pay_day", "kind"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recipient_name: Mapped[str] = mapped_column(String(160))
    issuer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    issuer_name: Mapped[str | None] = mapped_column(String(160))
    request_key: Mapped[str] = mapped_column(String(80))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(12))
    method: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(12))
    pay_day: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    issued_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    disputed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
