from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.enums import NotificationKind, UserRole
from app.finance_models import EmployeeWallet, JobRole, LedgerEntry, StaffPayment
from app.models import User, utcnow
from app.routers.finance import assigned, company_user, manages_company, money
from app.services.notifications import commit_and_notify, create_notification
from app.services.timeutils import local_today

router = APIRouter(prefix="/organizations/current/wallet", tags=["employee payments"])
Actor = Annotated[User, Depends(company_user)]
Session = Annotated[AsyncSession, Depends(get_session)]
Kind = Literal["salary", "advance", "bonus", "overtime", "transfer"]
Method = Literal["cash", "card"]
Status = Literal["scheduled", "pending", "disputed", "received", "returned", "cancelled"]
Action = Literal["issue", "receive", "dispute", "confirm_late", "return", "cancel"]
LABELS = {"salary": "Зарплата", "advance": "Аванс", "bonus": "Премия", "overtime": "Сверхурочные"}


class NewPayment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_key: str = Field(min_length=12, max_length=80)
    recipient_id: int = Field(gt=0)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    kind: Kind
    method: Method
    pay_day: date | None = None


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    recipient_id: int
    recipient_name: str
    issuer_id: int | None
    issuer_name: str | None
    kind: Kind
    method: Method
    amount: str
    pay_day: date
    status: Status
    issued_at: datetime | None
    disputed_at: datetime | None
    closed_at: datetime | None


class Summary(BaseModel):
    balance: str
    pending: int
    can_payroll: bool


class Member(BaseModel):
    id: int
    full_name: str


class PaymentPage(BaseModel):
    items: list[PaymentOut]
    next_before: int | None


class CalendarDay(BaseModel):
    day: date
    count: int


def output(row: StaffPayment):
    return PaymentOut(
        amount=money(row.amount_minor),
        **{key: getattr(row, key) for key in PaymentOut.model_fields if key != "amount"},
    )


async def payroll_right(user: User, session: AsyncSession) -> bool:
    if manages_company(user):
        return True
    return bool(
        await session.scalar(
            select(JobRole.id).where(
                JobRole.organization_id.is_(None),
                JobRole.name_key == "бухгалтер",
                JobRole.id.in_(assigned(user, user.id)),
            )
        )
    )


def wallet_scope(user: User):
    return (
        EmployeeWallet.organization_id == user.organization_id,
        EmployeeWallet.user_id == user.id,
    )


@router.get("", response_model=Summary)
async def summary(user: Actor, session: Session):
    balance = await session.scalar(select(EmployeeWallet.balance_minor).where(*wallet_scope(user)))
    pending = await session.scalar(
        select(func.count())
        .select_from(StaffPayment)
        .where(
            StaffPayment.organization_id == user.organization_id,
            StaffPayment.recipient_id == user.id,
            StaffPayment.status == "pending",
        )
    )
    return Summary(
        balance=money(balance or 0), pending=pending, can_payroll=await payroll_right(user, session)
    )


def members(user: User):
    return select(User.id, User.full_name).where(
        User.organization_id == user.organization_id,
        User.is_active.is_(True),
        User.role != UserRole.PERSONAL,
    )


@router.get("/members", response_model=list[Member])
async def find_members(
    user: Actor, session: Session, q: Annotated[str, Query(max_length=160)] = ""
):
    rows = await session.execute(
        members(user)
        .where(User.full_name.icontains(q.strip(), autoescape=True))
        .order_by(User.full_name, User.id)
        .limit(50)
    )
    return [Member(id=i, full_name=name) for i, name in rows]


async def payroll_scope(user: User, session: AsyncSession):
    criteria = [
        StaffPayment.organization_id == user.organization_id,
        StaffPayment.kind != "transfer",
    ]
    if not await payroll_right(user, session):
        criteria.append(StaffPayment.recipient_id == user.id)
    return criteria


@router.get("/calendar", response_model=list[CalendarDay])
async def calendar(start: date, end: date, user: Actor, session: Session):
    if not 0 <= (end - start).days <= 62:
        raise HTTPException(422, "Выберите период до 63 дней")
    rows = await session.execute(
        select(StaffPayment.pay_day, func.count())
        .where(
            *await payroll_scope(user, session),
            StaffPayment.pay_day.between(start, end),
            StaffPayment.status != "cancelled",
        )
        .group_by(StaffPayment.pay_day)
    )
    return [CalendarDay(day=day, count=count) for day, count in rows]


@router.get("/payments", response_model=PaymentPage)
async def history(
    user: Actor,
    session: Session,
    day: date | None = None,
    pending_only: bool = False,
    before: Annotated[int | None, Query(gt=0)] = None,
):
    if day is not None:
        query = select(StaffPayment).where(
            *await payroll_scope(user, session),
            StaffPayment.pay_day == day,
            StaffPayment.status != "cancelled",
        )
    else:
        query = select(StaffPayment).where(
            StaffPayment.organization_id == user.organization_id,
            or_(
                StaffPayment.recipient_id == user.id,
                StaffPayment.issuer_id == user.id,
                StaffPayment.creator_id == user.id,
            ),
        )
    if pending_only:
        query = query.where(StaffPayment.recipient_id == user.id, StaffPayment.status == "pending")
    if before:
        query = query.where(StaffPayment.id < before)
    rows = list(await session.scalars(query.order_by(StaffPayment.id.desc()).limit(51)))
    return PaymentPage(
        items=[output(r) for r in rows[:50]], next_before=rows[49].id if len(rows) > 50 else None
    )


async def notify(session: AsyncSession, recipient: int, title: str):
    await create_notification(
        session, recipient, NotificationKind.EVENT, title, "Подробности в разделе «Мой счёт»."
    )


@router.post("/payments", response_model=PaymentOut, status_code=201)
async def create(data: NewPayment, user: Actor, session: Session):
    transfer = data.kind == "transfer"
    if transfer and (data.pay_day is not None or data.recipient_id == user.id):
        raise HTTPException(422, "Выберите другого сотрудника. Перевод проводится сегодня.")
    if not transfer:
        if not await payroll_right(user, session):
            raise HTTPException(403, "Планировать выплаты может руководитель или бухгалтер")
        if not data.pay_day:
            raise HTTPException(422, "Укажите день выплаты")
    org_id, actor_id = user.organization_id, user.id
    scope = (
        StaffPayment.organization_id == org_id,
        StaffPayment.creator_id == actor_id,
        StaffPayment.request_key == data.request_key,
    )
    minor = int(data.amount * 100)

    def replay(row: StaffPayment):
        if (row.kind, row.method, row.amount_minor, row.recipient_id) != (
            data.kind,
            data.method,
            minor,
            data.recipient_id,
        ) or (not transfer and row.pay_day != data.pay_day):
            raise HTTPException(409, "Номер запроса уже использован для другой операции")
        return output(row)

    existing = await session.scalar(select(StaffPayment).where(*scope))
    if existing:
        return replay(existing)
    recipient = (
        await session.execute(members(user).where(User.id == data.recipient_id))
    ).one_or_none()
    if not recipient:
        raise HTTPException(404, "Сотрудник не найден в вашей компании")
    row = StaffPayment(
        organization_id=org_id,
        creator_id=actor_id,
        recipient_id=recipient.id,
        recipient_name=recipient.full_name,
        issuer_id=actor_id if transfer else None,
        issuer_name=user.full_name if transfer else None,
        request_key=data.request_key,
        amount_minor=minor,
        kind=data.kind,
        method=data.method,
        pay_day=data.pay_day or local_today(user),
        status="pending" if transfer else "scheduled",
        issued_at=utcnow() if transfer else None,
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(select(StaffPayment).where(*scope))
        if existing:
            return replay(existing)
        raise HTTPException(409, "Такая выплата уже назначена сотруднику на этот день") from None
    if transfer:
        result = await session.execute(
            update(EmployeeWallet)
            .where(*wallet_scope(user), EmployeeWallet.balance_minor >= minor)
            .values(balance_minor=EmployeeWallet.balance_minor - minor)
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Недостаточно средств на личном счёте")
        await notify(session, row.recipient_id, "Подтвердите получение перевода")
    await commit_and_notify(session)
    return output(row)


async def credit(session: AsyncSession, org_id: int, member_id: int, amount: int):
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = insert(EmployeeWallet).values(
        organization_id=org_id, user_id=member_id, balance_minor=amount
    )
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=["organization_id", "user_id"],
            set_={"balance_minor": EmployeeWallet.balance_minor + amount},
        )
    )


@router.post("/payments/{payment_id}/{action}", response_model=PaymentOut)
async def transition(payment_id: int, action: Action, user: Actor, session: Session):
    scope = (StaffPayment.organization_id == user.organization_id, StaffPayment.id == payment_id)
    row = await session.scalar(select(StaffPayment).where(*scope))
    if not row:
        raise HTTPException(404, "Операция не найдена")
    transfer = row.kind == "transfer"
    if action in ("receive", "confirm_late", "dispute"):
        permitted = row.recipient_id == user.id
    elif transfer:
        permitted = action == "return" and row.issuer_id == user.id
    else:
        permitted = await payroll_right(user, session) and (
            action == "cancel" or row.recipient_id != user.id
        )
    if not permitted:
        raise HTTPException(403, "Это действие вам недоступно")

    source, target = {
        "issue": ("scheduled", "pending"),
        "cancel": ("scheduled", "cancelled"),
        "receive": ("pending", "received"),
        "dispute": ("pending", "disputed"),
        "confirm_late": ("disputed", "received"),
        "return": ("disputed", "returned"),
    }[action]
    if (
        row.status == target
        or (action == "issue" and row.issued_at is not None)
        or (action == "dispute" and row.disputed_at is not None)
    ):
        return output(row)
    if action == "issue":
        if row.pay_day > local_today(user):
            raise HTTPException(409, "День выплаты ещё не наступил")
        if await session.scalar(members(user).where(User.id == row.recipient_id)) is None:
            raise HTTPException(409, "Сотрудник больше не активен в компании")
    now = utcnow()
    values = {"status": target}
    if action == "issue":
        values.update(issuer_id=user.id, issuer_name=user.full_name, issued_at=now)
    elif action == "dispute":
        values.update(disputed_at=now)
    else:
        values.update(closed_at=now, closed_by=user.id)
    changed = await session.execute(
        update(StaffPayment)
        .where(*scope, StaffPayment.status == source)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    await session.refresh(row)
    if changed.rowcount != 1:
        if row.status == target:
            return output(row)
        raise HTTPException(409, "Статус уже изменился. Обновите список операций.")
    if action == "issue":
        session.add(
            LedgerEntry(
                organization_id=user.organization_id,
                author_id=user.id,
                author_name=user.full_name,
                request_key=str(uuid4()),
                kind="expense",
                amount_minor=row.amount_minor,
                business_date=local_today(user),
                category=LABELS[row.kind],
                note=row.recipient_name,
                payroll_id=row.id,
            )
        )
        await notify(session, row.recipient_id, "Подтвердите получение выплаты")
    elif target == "received":
        await credit(session, row.organization_id, row.recipient_id, row.amount_minor)
        await notify(session, row.issuer_id, "Получение денег подтверждено")
    elif action == "dispute":
        await notify(session, row.issuer_id, "Сотрудник сообщил, что деньги не получены")
    elif action == "return":
        if transfer:
            await credit(session, row.organization_id, row.issuer_id, row.amount_minor)
        else:
            await session.execute(
                update(LedgerEntry)
                .where(LedgerEntry.payroll_id == row.id)
                .values(
                    voided_at=now,
                    voided_by_id=user.id,
                    voided_by_name=user.full_name,
                    void_reason="Возврат после сверки выплаты",
                )
            )
        await notify(session, row.recipient_id, "Возврат денег зарегистрирован")
    await commit_and_notify(session)
    return output(row)
