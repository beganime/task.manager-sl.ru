from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user
from app.enums import NotificationKind, UserRole
from app.models import Organization, PurchaseRequest, User, utcnow
from app.security import hash_password, login_limiter
from app.services.notifications import create_notification, commit_and_notify
from app.services.access import is_platform_admin

router = APIRouter(tags=["sales"])


class Order(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    company: str = Field(min_length=2, max_length=160)
    contact: str = Field(min_length=2, max_length=160)
    email: EmailStr
    seats: Literal[150, 1000, 10000]


class OrderOut(Order):
    model_config = ConfigDict(from_attributes=True)
    id: int
    contract: str | None
    created_at: datetime
    activated_at: datetime | None
    organization_id: int | None


class Payment(BaseModel):
    contract: str = Field(min_length=1, max_length=120, pattern=r"\S")
    admin_email: EmailStr
    password: str = Field(min_length=12, max_length=128)


def owner(user: User = Depends(get_current_user)) -> User:
    if not is_platform_admin(user):
        raise HTTPException(403, "Доступно владельцу платформы")
    return user


@router.post("/public/purchases", status_code=201)
async def order(data: Order, http: Request, session: AsyncSession = Depends(get_session)):
    key = "purchase:" + (http.client.host if http.client else "unknown")
    if login_limiter.is_blocked(key, 6, 600):
        raise HTTPException(429, "Попробуйте через 10 минут")
    login_limiter.hit(key)
    request = PurchaseRequest(**data.model_dump())
    session.add(request)
    await session.flush()
    recipient = await session.scalar(select(User.id).where(User.is_active.is_(True),
        (User.is_superadmin.is_(True)) | (User.role == UserRole.SUPERADMIN)).limit(1))
    if recipient:
        await create_notification(session, recipient, NotificationKind.EVENT, "Заявка на покупку тарифа",
                                  f"{request.company} · {request.seats} мест. Откройте раздел «Покупки» в админке.")
    await commit_and_notify(session)
    return {"id": request.id}


@router.get("/admin/purchases", response_model=list[OrderOut], dependencies=[Depends(owner)])
async def orders(session: AsyncSession = Depends(get_session)):
    return list(await session.scalars(select(PurchaseRequest).order_by(PurchaseRequest.id.desc())))


@router.post("/admin/purchases/{order_id}/activate", response_model=OrderOut, dependencies=[Depends(owner)])
async def activate(order_id: int, data: Payment, session: AsyncSession = Depends(get_session)):
    order = await session.get(PurchaseRequest, order_id, with_for_update=True)
    if order is None:
        raise HTTPException(404, "Заявка не найдена")
    if order.organization_id:
        if order.contract != data.contract.strip():
            raise HTTPException(409, "Заявка уже активирована с другим договором")
        return order
    org = Organization(name=order.company, seat_limit=order.seats)
    try:
        session.add(org)
        await session.flush()
        session.add(User(email=str(data.admin_email).lower(), full_name=order.contact,
                         password_hash=hash_password(data.password), role=UserRole.ADMIN,
                         organization_id=org.id))
        order.organization_id = org.id
        order.contract = data.contract.strip()
        order.activated_at = utcnow()
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "Компания, договор или логин администратора уже зарегистрированы") from None
    return order
