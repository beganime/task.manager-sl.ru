import asyncio

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.dependencies import require_roles
from app.enums import UserRole
from app.models import TelegramLeadChannel, TelegramSubscription, TesterApplication, User
from app.routers.integrations import _send_telegram
from app.schemas import TesterApplicationCreate, TesterApplicationOut, TesterApplicationUpdate

router = APIRouter(tags=["public"])
ADMIN_ROLES = (UserRole.LEADER, UserRole.ADMIN)


async def _notify_test_application(session: AsyncSession, item: TesterApplication) -> None:
    settings = get_settings()
    chat_ids: set[str] = set()
    if settings.tester_notification_chat_id:
        chat_ids.add(settings.tester_notification_chat_id)
    channel = await session.scalar(
        select(TelegramLeadChannel).where(
            TelegramLeadChannel.source == "tester_applications"
        )
    )
    if channel is not None:
        chat_ids.add(channel.chat_id)
    chat_ids.update(
        await session.scalars(
            select(TelegramSubscription.chat_id)
            .join(User, User.id == TelegramSubscription.user_id)
            .where(User.is_active.is_(True), User.role.in_(ADMIN_ROLES))
        )
    )
    text = (
        "🧪 Новая заявка в тестирование Elite Task\n\n"
        f"ФИО: {item.full_name}\nEmail: {item.email}\n"
        f"Страна и город: {item.country}, {item.city}\n"
        f"Язык: {item.locale.upper()}\nКомментарий: {item.comment or '—'}"
    )
    for chat_id in chat_ids:
        try:
            thread_id = channel.message_thread_id if channel and channel.chat_id == chat_id else None
            await asyncio.to_thread(_send_telegram, chat_id, text, None, thread_id)
        except Exception:
            continue


@router.post("/public/tester-applications", status_code=status.HTTP_201_CREATED)
async def create_tester_application(
    payload: TesterApplicationCreate,
    session: AsyncSession = Depends(get_session),
) -> dict[str, int | str]:
    if payload.website:
        return {"id": 0, "status": "received"}
    duplicate = await session.scalar(
        select(TesterApplication.id).where(
            TesterApplication.email == str(payload.email).lower(),
            TesterApplication.status.in_(("new", "contacted", "accepted")),
        )
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="Заявка с этой почтой уже получена")
    item = TesterApplication(
        full_name=payload.full_name,
        email=str(payload.email).lower(),
        country=payload.country,
        city=payload.city,
        comment=payload.comment,
        locale=payload.locale,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    await _notify_test_application(session, item)
    return {"id": item.id, "status": "received"}


@router.get("/admin/tester-applications", response_model=list[TesterApplicationOut])
async def list_tester_applications(
    _: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> list[TesterApplication]:
    return list(await session.scalars(select(TesterApplication).order_by(TesterApplication.created_at.desc())))


@router.patch("/admin/tester-applications/{application_id}", response_model=TesterApplicationOut)
async def update_tester_application(
    application_id: int,
    payload: TesterApplicationUpdate,
    _: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> TesterApplication:
    item = await session.get(TesterApplication, application_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Заявка не найдена")
    item.status = payload.status
    await session.commit()
    await session.refresh(item)
    return item


@router.delete("/admin/tester-applications/{application_id}", status_code=204)
async def delete_tester_application(
    application_id: int,
    _: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> Response:
    item = await session.get(TesterApplication, application_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Заявка не найдена")
    await session.delete(item)
    await session.commit()
    return Response(status_code=204)
