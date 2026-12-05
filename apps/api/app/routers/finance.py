from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user
from app.enums import UserRole
from app.finance_models import JobRole, LedgerEntry, StaffRole
from app.models import User, utcnow
from app.services.access import is_platform_admin
from app.services.timeutils import local_today

router = APIRouter(prefix="/organizations/current", tags=["company finance"])
Kind = Literal["income", "expense"]


class Permissions(BaseModel):
    view_ledger: bool = False
    post_income: bool = False
    post_expense: bool = False


class RoleInput(Permissions):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=2, max_length=80)


class RoleOut(RoleInput):
    model_config = ConfigDict(from_attributes=True)
    id: int
    organization_id: int | None


class Assignment(BaseModel):
    role_ids: list[int] = Field(max_length=100)


class EntryInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    request_key: str = Field(min_length=12, max_length=80)
    kind: Kind
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    business_date: date
    category: str = Field(min_length=1, max_length=80)
    note: str = Field(default="", max_length=500)


class EntryOut(BaseModel):
    payroll_id: int | None = None
    id: int
    kind: Kind
    amount: str
    business_date: date
    category: str
    note: str
    author_name: str
    created_at: datetime

    voided_at: datetime | None
    voided_by_name: str | None
    void_reason: str | None


class VoidInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    reason: str = Field(min_length=2, max_length=500)


class LedgerOut(BaseModel):
    currency: Literal["TMT"] = "TMT"
    income: str | None = None
    expense: str | None = None
    balance: str | None = None
    entries: list[EntryOut]
    next_before: int | None


def company_user(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.organization_id is None or user.role == UserRole.PERSONAL:
        raise HTTPException(403, "Доступно сотрудникам компании")
    return user


def manages_company(user: User) -> bool:
    return is_platform_admin(user) or user.role in (UserRole.ADMIN, UserRole.LEADER)


def company_admin(user: Annotated[User, Depends(company_user)]) -> User:
    if not manages_company(user):
        raise HTTPException(403, "Должности назначает администратор компании")
    return user


def catalog(user: User):
    return or_(JobRole.organization_id.is_(None), JobRole.organization_id == user.organization_id)


@router.get("/roles", response_model=list[RoleOut])
async def roles(
    user: Annotated[User, Depends(company_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    return list(await session.scalars(select(JobRole).where(catalog(user)).order_by(JobRole.id)))


@router.post("/roles", response_model=RoleOut, status_code=201)
async def add_role(
    data: RoleInput,
    user: Annotated[User, Depends(company_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    key = data.name.casefold()
    if await session.scalar(select(JobRole.id).where(catalog(user), JobRole.name_key == key)):
        raise HTTPException(409, "Должность с таким названием уже есть")
    role = JobRole(organization_id=user.organization_id, name_key=key, **data.model_dump())
    session.add(role)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "Должность с таким названием уже есть") from None
    return role


def assigned(user: User, member_id: int):
    return select(StaffRole.role_id).where(
        StaffRole.organization_id == user.organization_id, StaffRole.user_id == member_id
    )


async def member_or_404(user: User, member_id: int, session: AsyncSession, lock: bool = False):
    query = select(User.id).where(
        User.id == member_id,
        User.organization_id == user.organization_id,
        User.role != UserRole.PERSONAL,
    )
    if lock:
        query = query.with_for_update()
    if await session.scalar(query) is None:
        raise HTTPException(404, "Сотрудник не найден")


@router.get("/roles/members/{member_id}", response_model=Assignment)
async def member_roles(
    member_id: int,
    user: Annotated[User, Depends(company_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    await member_or_404(user, member_id, session)
    return Assignment(role_ids=list(await session.scalars(assigned(user, member_id))))


@router.put("/roles/members/{member_id}", response_model=Assignment)
async def set_roles(
    member_id: int,
    data: Assignment,
    user: Annotated[User, Depends(company_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    await member_or_404(user, member_id, session, lock=True)
    ids = set(data.role_ids)
    available = set(
        await session.scalars(select(JobRole.id).where(catalog(user), JobRole.id.in_(ids)))
    )
    if ids != available:
        raise HTTPException(422, "Выберите должности своей компании")
    await session.execute(
        delete(StaffRole).where(
            StaffRole.organization_id == user.organization_id, StaffRole.user_id == member_id
        )
    )
    session.add_all(
        [StaffRole(user_id=member_id, organization_id=user.organization_id, role_id=i) for i in ids]
    )
    await session.commit()
    return Assignment(role_ids=sorted(ids))


@router.get("/finance/access", response_model=Permissions)
async def permissions(
    user: Annotated[User, Depends(company_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Permissions:
    if manages_company(user):
        return Permissions(view_ledger=True, post_income=True, post_expense=True)
    roles = list(
        await session.scalars(
            select(JobRole).where(catalog(user), JobRole.id.in_(assigned(user, user.id)))
        )
    )
    return Permissions(
        view_ledger=any(r.view_ledger for r in roles),
        post_income=any(r.post_income for r in roles),
        post_expense=any(r.post_expense for r in roles),
    )


def money(minor: int) -> str:
    return format(Decimal(minor).scaleb(-2), ".2f")


def entry_out(row: LedgerEntry) -> EntryOut:
    return EntryOut(
        payroll_id=row.payroll_id,
        id=row.id,
        kind=row.kind,
        amount=money(row.amount_minor),
        business_date=row.business_date,
        category=row.category,
        note=row.note,
        author_name=row.author_name,
        created_at=row.created_at,
        voided_at=row.voided_at,
        voided_by_name=row.voided_by_name,
        void_reason=row.void_reason,
    )


@router.get("/finance", response_model=LedgerOut)
async def ledger(
    user: Annotated[User, Depends(company_user)],
    rights: Annotated[Permissions, Depends(permissions)],
    session: Annotated[AsyncSession, Depends(get_session)],
    before: Annotated[int | None, Query(gt=0)] = None,
):
    if not (rights.view_ledger or rights.post_income or rights.post_expense):
        raise HTTPException(403, "Нет доступа к счёту")
    scope = LedgerEntry.organization_id == user.organization_id
    query = select(LedgerEntry).where(scope)
    totals = {}
    if rights.view_ledger:
        amounts = dict(
            (
                await session.execute(
                    select(LedgerEntry.kind, func.sum(LedgerEntry.amount_minor))
                    .where(scope, LedgerEntry.voided_at.is_(None))
                    .group_by(LedgerEntry.kind)
                )
            ).all()
        )
        income, expense = amounts.get("income", 0), amounts.get("expense", 0)
        totals = {
            "income": money(income),
            "expense": money(expense),
            "balance": money(income - expense),
        }
    else:
        query = query.where(LedgerEntry.author_id == user.id)
    if before is not None:
        query = query.where(LedgerEntry.id < before)
    rows = list(await session.scalars(query.order_by(LedgerEntry.id.desc()).limit(51)))
    return LedgerOut(
        **totals,
        entries=[entry_out(row) for row in rows[:50]],
        next_before=rows[49].id if len(rows) > 50 else None,
    )


@router.post("/finance/entries", response_model=EntryOut, status_code=201)
async def post_entry(
    data: EntryInput,
    user: Annotated[User, Depends(company_user)],
    rights: Annotated[Permissions, Depends(permissions)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    allowed = rights.post_income if data.kind == "income" else rights.post_expense
    if not allowed:
        raise HTTPException(403, "Нет права на этот вид операции")
    if data.business_date > local_today(user):
        raise HTTPException(422, "Дата операции не может быть в будущем")
    values = data.model_dump(exclude={"amount", "request_key"})
    values["amount_minor"] = int(data.amount * 100)
    org_id, author_id = user.organization_id, user.id
    row = LedgerEntry(
        organization_id=org_id,
        author_id=author_id,
        author_name=user.full_name,
        request_key=data.request_key,
        **values,
    )
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        row = await session.scalar(
            select(LedgerEntry).where(
                LedgerEntry.organization_id == org_id,
                LedgerEntry.author_id == author_id,
                LedgerEntry.request_key == data.request_key,
            )
        )
        if row is None:
            raise
        if any(getattr(row, key) != value for key, value in values.items()):
            raise HTTPException(409, "Номер операции уже использован для другой записи") from None
    return entry_out(row)


@router.post("/finance/entries/{entry_id}/void", response_model=EntryOut)
async def void_entry(
    entry_id: int,
    data: VoidInput,
    user: Annotated[User, Depends(company_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
):
    row = await session.scalar(
        select(LedgerEntry)
        .where(LedgerEntry.id == entry_id, LedgerEntry.organization_id == user.organization_id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(404, "Операция не найдена")
    if row.payroll_id is not None:
        raise HTTPException(409, "Оформите возврат через карточку выплаты")
    if row.voided_at is None:
        row.voided_at = utcnow()
        row.voided_by_id = user.id
        row.voided_by_name = user.full_name
        row.void_reason = data.reason
        await session.commit()
    return entry_out(row)
