from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
from datetime import UTC, datetime, time, timedelta
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.dependencies import get_current_user, require_roles
from app.enums import NotificationKind, TaskPriority, TaskStatus, UserRole
from app.models import (
    ActivityLog,
    ExternalLead,
    IntegrationKey,
    Project,
    ProjectMember,
    Task,
    TaskTag,
    TelegramDraft,
    TelegramLeadChannel,
    TelegramLinkCode,
    TelegramSubscription,
    TelegramTaskReceipt,
    User,
    utcnow,
)
from app.routers.tasks import create_task, update_task
from app.schemas import (
    CrmLeadIn,
    CrmWeeklyReportIn,
    IntegrationKeyCreate,
    IntegrationKeyCreated,
    IntegrationKeyOut,
    TaskCreate,
    TaskOut,
    TaskUpdate,
    TelegramLinkOut,
    TelegramStatusOut,
)
from app.services.access import can_close_root_task, is_task_participant
from app.services.notifications import commit_and_notify, create_notification
from app.services.timeutils import local_now

router = APIRouter(prefix="/integrations", tags=["integrations"])
ADMIN_ROLES = (UserRole.LEADER, UserRole.ADMIN)


def _hash_key(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


async def integration_owner(
    api_key: str = Header(alias="X-API-Key"),
    session: AsyncSession = Depends(get_session),
) -> User:
    record = await session.scalar(
        select(IntegrationKey).where(
            IntegrationKey.key_hash == _hash_key(api_key),
            IntegrationKey.is_active.is_(True),
        )
    )
    if record is None:
        raise HTTPException(status_code=401, detail="Недействительный интеграционный ключ")
    owner = await session.get(User, record.owner_id)
    if owner is None or not owner.is_active:
        raise HTTPException(status_code=401, detail="Владелец интеграции недоступен")
    record.last_used_at = utcnow()
    await session.commit()
    return owner


@router.get("/keys", response_model=list[IntegrationKeyOut])
async def list_keys(
    user: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> list[IntegrationKey]:
    return list(
        await session.scalars(
            select(IntegrationKey)
            .where(IntegrationKey.owner_id == user.id)
            .order_by(IntegrationKey.created_at.desc())
        )
    )


@router.post("/keys", response_model=IntegrationKeyCreated, status_code=201)
async def create_key(
    payload: IntegrationKeyCreate,
    user: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> IntegrationKeyCreated:
    raw_key = f"et_live_{secrets.token_urlsafe(32)}"
    record = IntegrationKey(
        owner_id=user.id,
        name=payload.name.strip(),
        key_prefix=raw_key[:16],
        key_hash=_hash_key(raw_key),
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return IntegrationKeyCreated(
        id=record.id,
        name=record.name,
        key_prefix=record.key_prefix,
        is_active=record.is_active,
        created_at=record.created_at,
        last_used_at=record.last_used_at,
        api_key=raw_key,
    )


@router.delete("/keys/{key_id}", status_code=204)
async def revoke_key(
    key_id: int,
    user: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> Response:
    record = await session.scalar(
        select(IntegrationKey).where(
            IntegrationKey.id == key_id, IntegrationKey.owner_id == user.id
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Ключ не найден")
    record.is_active = False
    await session.commit()
    return Response(status_code=204)


@router.post("/v1/tasks", response_model=TaskOut, status_code=201)
async def bridge_create_task(
    payload: TaskCreate,
    owner: User = Depends(integration_owner),
    session: AsyncSession = Depends(get_session),
) -> TaskOut:
    return await create_task(payload, owner, session)


@router.get("/v1/projects")
async def bridge_projects(
    owner: User = Depends(integration_owner),
    session: AsyncSession = Depends(get_session),
) -> list[dict[str, Any]]:
    member_projects = select(ProjectMember.project_id).where(ProjectMember.user_id == owner.id)
    projects = list(
        await session.scalars(
            select(Project).where(
                Project.is_archived.is_(False),
                Project.organization_id == owner.organization_id,
                (Project.owner_id == owner.id) | Project.id.in_(member_projects),
            )
        )
    )
    return [{"id": item.id, "name": item.name, "color": item.color} for item in projects]


@router.get("/v1/users")
async def bridge_users(
    _: User = Depends(integration_owner),
    session: AsyncSession = Depends(get_session),
) -> list[dict[str, Any]]:
    users = list(await session.scalars(select(User).where(User.is_active.is_(True), User.organization_id == _.organization_id)))
    return [{"id": item.id, "full_name": item.full_name, "email": item.email} for item in users]


async def _publish_lead(session: AsyncSession, lead: ExternalLead) -> bool:
    if lead.group_message_id is not None:
        return True
    channel = await session.scalar(
        select(TelegramLeadChannel).where(TelegramLeadChannel.source == lead.source)
    )
    if channel is None:
        return False
    result = await asyncio.to_thread(
        _send_telegram,
        channel.chat_id,
        _lead_text(lead),
        _lead_buttons(lead),
        channel.message_thread_id,
    )
    message = result.get("result") or {}
    if not result.get("ok") or not message.get("message_id"):
        raise HTTPException(status_code=502, detail="Telegram не принял карточку заявки")
    lead.group_chat_id = channel.chat_id
    lead.group_message_id = int(message["message_id"])
    await session.commit()
    return True


@router.post("/v1/crm/leads", status_code=202)
async def bridge_crm_lead(
    payload: CrmLeadIn,
    _: User = Depends(integration_owner),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    if _.organization_id != 1:
        raise HTTPException(403, "Интеграция Manager SL доступна только Students Life")
    lead = await session.scalar(
        select(ExternalLead).where(
            ExternalLead.source == "manager_sl",
            ExternalLead.external_id == payload.external_id,
        )
    )
    if lead is None:
        lead = ExternalLead(
            source="manager_sl",
            external_id=payload.external_id,
            full_name=payload.full_name,
            phone=payload.phone,
            email=payload.email,
            direction=payload.direction,
            crm_url=payload.crm_url,
            occurred_at=payload.occurred_at,
        )
        session.add(lead)
        await session.commit()
        await session.refresh(lead)
    else:
        lead.full_name = payload.full_name
        lead.phone = payload.phone
        lead.email = payload.email
        lead.direction = payload.direction
        lead.crm_url = payload.crm_url
        await session.commit()
    notified = await _publish_lead(session, lead)
    return {"id": lead.id, "notified": notified, "status": lead.status}


@router.post("/v1/crm/reports", status_code=202)
async def bridge_crm_report(
    payload: CrmWeeklyReportIn,
    _: User = Depends(integration_owner),
    session: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    if _.organization_id != 1:
        raise HTTPException(403, "Интеграция Manager SL доступна только Students Life")
    channel = await session.scalar(
        select(TelegramLeadChannel).where(TelegramLeadChannel.source == "manager_sl")
    )
    if channel is None:
        raise HTTPException(status_code=409, detail="Сначала выполните /leads_here в рабочей группе")
    rate = round(payload.processed * 100 / payload.total) if payload.total else 0
    lines = [
        f"📊 Заявки за {payload.period_label}",
        "",
        f"Всего: {payload.total}",
        f"Взято в работу: {payload.claimed}",
        f"Обработано: {payload.processed}",
        f"Не обработано: {payload.unprocessed}",
        f"Результативность: {rate}%",
    ]
    if payload.average_claim_minutes is not None:
        lines.append(f"Среднее время реакции: {payload.average_claim_minutes} мин.")
    if payload.managers:
        lines.extend(["", "По менеджерам:", *payload.managers])
    result = await asyncio.to_thread(
        _send_telegram,
        channel.chat_id,
        "\n".join(lines),
        None,
        channel.message_thread_id,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail="Telegram не принял недельный отчёт")
    return {"sent": True}


async def _lead_project(session: AsyncSession, actor: User) -> Project:
    settings = get_settings()
    project = await session.scalar(
        select(Project).where(
            Project.name == settings.crm_lead_project_name,
            Project.organization_id == 1,
            Project.is_personal.is_(False),
        )
    )
    if project is None:
        owner = await session.scalar(
            select(User)
            .where(
                User.is_active.is_(True),
                User.organization_id == 1,
                User.role.in_((UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER)),
            )
            .order_by(User.id)
        )
        if owner is None:
            raise RuntimeError("Нет активного руководителя для проекта заявок")
        project = Project(
            name=settings.crm_lead_project_name,
            organization_id=1,
            description="Автоматические задачи по заявкам Students Life",
            owner_id=owner.id,
            color="#F07A2B",
        )
        session.add(project)
        await session.flush()
        session.add(ProjectMember(project_id=project.id, user_id=owner.id))
    membership = await session.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == actor.id,
        )
    )
    if membership is None:
        session.add(ProjectMember(project_id=project.id, user_id=actor.id))
    return project


async def _create_lead_task(
    session: AsyncSession, lead: ExternalLead, actor: User
) -> Task:
    if lead.task_id is not None:
        task = await session.get(Task, lead.task_id)
        if task is not None:
            return task
    project = await _lead_project(session, actor)
    description = "\n".join(
        [
            f"Клиент: {lead.full_name}",
            f"Телефон: {lead.phone or '—'}",
            f"Email: {lead.email or '—'}",
            f"Направление: {lead.direction or '—'}",
            f"CRM: {lead.crm_url or 'manager-sl.ru'}",
        ]
    )
    task = Task(
        project_id=project.id,
        creator_id=project.owner_id,
        primary_assignee_id=actor.id,
        title=f"Обработать заявку: {lead.full_name}"[:240],
        description=description,
        status=TaskStatus.NEW,
        priority=TaskPriority.HIGH,
        due_at=utcnow() + timedelta(hours=24),
        estimate_minutes=30,
    )
    session.add(task)
    await session.flush()
    session.add_all(
        [TaskTag(task_id=task.id, name=name) for name in ("crm", "лид", "сайт")]
    )
    session.add(
        ActivityLog(
            task_id=task.id,
            actor_id=project.owner_id,
            action="task.created_from_crm",
            details={"external_lead_id": lead.external_id},
        )
    )
    await create_notification(
        session,
        actor.id,
        NotificationKind.ASSIGNED,
        "Назначена новая заявка с сайта",
        task.title,
        task.id,
    )
    lead.task_id = task.id
    return task


@router.post("/telegram/link", response_model=TelegramLinkOut)
async def create_telegram_link(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TelegramLinkOut:
    settings = get_settings()
    code = secrets.token_urlsafe(24)
    expires_at = utcnow() + timedelta(minutes=15)
    await session.execute(delete(TelegramLinkCode).where(TelegramLinkCode.user_id == user.id))
    session.add(TelegramLinkCode(user_id=user.id, code=code, expires_at=expires_at))
    await session.commit()
    username = settings.telegram_bot_username.lstrip("@")
    return TelegramLinkOut(
        bot_username=username,
        deep_link=f"https://t.me/{username}?start={code}",
        expires_at=expires_at,
    )


@router.get("/telegram/status", response_model=TelegramStatusOut)
async def telegram_status(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TelegramStatusOut:
    item = await session.scalar(
        select(TelegramSubscription).where(
            TelegramSubscription.user_id == user.id,
            TelegramSubscription.is_active.is_(True),
        )
    )
    return TelegramStatusOut(connected=item is not None, username=item.username if item else None)


def _telegram_request(method: str, payload: dict[str, Any]) -> dict[str, Any]:
    token = get_settings().telegram_bot_token
    if not token:
        return {"ok": False, "description": "Telegram is not configured"}
    request = Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=8) as response:  # noqa: S310 - fixed Telegram API endpoint
        return json.loads(response.read().decode("utf-8"))


def _send_telegram(
    chat_id: str,
    text: str,
    buttons: list[list[tuple[str, str]]] | None = None,
    message_thread_id: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
    if message_thread_id is not None:
        payload["message_thread_id"] = message_thread_id
    if buttons:
        payload["reply_markup"] = {
            "inline_keyboard": [
                [{"text": label, "callback_data": value} for label, value in row]
                for row in buttons
            ]
        }
    return _telegram_request("sendMessage", payload)


def _edit_telegram(
    chat_id: str,
    message_id: int,
    text: str,
    buttons: list[list[tuple[str, str]]] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
    }
    payload["reply_markup"] = {
        "inline_keyboard": [
            [{"text": label, "callback_data": value} for label, value in row]
            for row in (buttons or [])
        ]
    }
    return _telegram_request("editMessageText", payload)


def _crm_request(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    if not settings.manager_sl_service_token:
        raise RuntimeError("MANAGER_SL_SERVICE_TOKEN is not configured")
    request = Request(
        f"{settings.manager_sl_api_url.rstrip('/')}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.manager_sl_service_token}",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=10) as response:  # noqa: S310 - configured CRM origin
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1000]
        raise RuntimeError(f"ManagerSL HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        raise RuntimeError("ManagerSL is temporarily unavailable") from exc


def _lead_text(lead: ExternalLead, claimant: User | None = None, processed: bool = False) -> str:
    lines = [
        "Новая заявка с сайта Students Life",
        "",
        f"Клиент: {lead.full_name}",
        f"Телефон: {lead.phone or '—'}",
        f"Email: {lead.email or '—'}",
        f"Направление: {lead.direction or '—'}",
    ]
    if claimant:
        lines.extend(["", f"Менеджер: {claimant.full_name}"])
    if processed:
        lines.extend(["", "✅ Клиент обработан"])
    return "\n".join(lines)


def _lead_buttons(lead: ExternalLead, claimed: bool = False) -> list[list[tuple[str, str]]]:
    first = ("👤 Взять клиента", f"lead:claim:{lead.id}")
    if claimed:
        first = ("👤 Клиент закреплён", f"lead:noop:{lead.id}")
    return [[first, ("✅ Клиент обработан", f"lead:processed:{lead.id}")]]


async def _linked_user(session: AsyncSession, chat_id: str) -> tuple[TelegramSubscription, User] | None:
    subscription = await session.scalar(
        select(TelegramSubscription).where(
            TelegramSubscription.chat_id == chat_id,
            TelegramSubscription.is_active.is_(True),
        )
    )
    if subscription is None:
        return None
    user = await session.get(User, subscription.user_id)
    return (subscription, user) if user is not None and user.is_active else None


async def _save_draft(
    session: AsyncSession, user: User, chat_id: str, step: str, payload: dict[str, Any]
) -> TelegramDraft:
    draft = await session.scalar(select(TelegramDraft).where(TelegramDraft.user_id == user.id))
    if draft is None:
        draft = TelegramDraft(user_id=user.id, chat_id=chat_id, step=step, payload=payload)
        session.add(draft)
    else:
        draft.chat_id = chat_id
        draft.step = step
        draft.payload = payload
    draft.expires_at = utcnow() + timedelta(minutes=30)
    await session.commit()
    return draft


def _button_rows(items: list[tuple[str, str]], columns: int = 1) -> list[list[tuple[str, str]]]:
    return [items[index : index + columns] for index in range(0, min(len(items), 30), columns)]


ASSIGNEE_PAGE_SIZE = 8


async def _show_assignee_picker(
    session: AsyncSession,
    user: User,
    chat_id: str,
    *,
    page: int = 0,
    query: str = "",
) -> None:
    statement = select(User).where(
        User.organization_id == user.organization_id,
        User.is_active.is_(True),
        User.role.in_((UserRole.MANAGER, UserRole.CHIEF_MANAGER)),
    )
    normalized = query.strip().lower()
    if normalized:
        pattern = f"%{normalized}%"
        statement = statement.where(
            func.lower(User.full_name).like(pattern) | func.lower(User.email).like(pattern)
        )
    employees = list(await session.scalars(statement.order_by(User.full_name)))
    total_pages = max(1, (len(employees) + ASSIGNEE_PAGE_SIZE - 1) // ASSIGNEE_PAGE_SIZE)
    page = min(max(page, 0), total_pages - 1)
    visible = employees[page * ASSIGNEE_PAGE_SIZE : (page + 1) * ASSIGNEE_PAGE_SIZE]
    payload = {"assignee_page": page, "assignee_query": normalized}
    await _save_draft(session, user, chat_id, "assignee", payload)
    buttons = _button_rows(
        [(item.full_name, f"new:assignee:{item.id}") for item in visible], columns=2
    )
    navigation: list[tuple[str, str]] = []
    if page > 0:
        navigation.append(("← Назад", f"new:people:{page - 1}"))
    if page + 1 < total_pages:
        navigation.append(("Дальше →", f"new:people:{page + 1}"))
    if navigation:
        buttons.append(navigation)
    buttons.append([("🔎 Найти сотрудника", "new:search"), ("Отмена", "new:cancel")])
    title = "Выберите исполнителя"
    if normalized:
        title += f"\nПоиск: «{query.strip()}»"
    title += f"\nСтраница {page + 1} из {total_pages}"
    if not visible:
        title += "\n\nНикого не найдено. Попробуйте другой запрос."
    await asyncio.to_thread(_send_telegram, chat_id, title, buttons)


async def _begin_task_wizard(session: AsyncSession, user: User, chat_id: str) -> None:
    if user.role not in (UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER):
        await asyncio.to_thread(_send_telegram, chat_id, "Назначать корпоративные задачи может только руководство.")
        return
    await _show_assignee_picker(session, user, chat_id)


def _task_preview(payload: dict[str, Any], assignee: User, project: Project) -> str:
    due = datetime.fromisoformat(str(payload["due_at"])).astimezone(ZoneInfo(assignee.timezone))
    return (
        "Проверьте задачу перед отправкой\n\n"
        f"Исполнитель: {assignee.full_name}\nПроект: {project.name}\n"
        f"Задача: {payload['title']}\nСрок: {due:%d.%m.%Y %H:%M}\n"
        f"Оценка: {payload['estimate_minutes']} мин."
    )


def parse_quick_task(text: str, now: datetime) -> tuple[str, TaskPriority, datetime]:
    title = re.sub(r"\s+", " ", text.strip())
    priority = TaskPriority.MEDIUM
    day = now.date()
    if re.search(r"\bсделать\s+сегодня\b", title, re.IGNORECASE):
        priority = TaskPriority.CRITICAL
    elif re.search(r"\bсделать\s+завтра\b", title, re.IGNORECASE):
        priority = TaskPriority.HIGH
        day += timedelta(days=1)
    return title, priority, datetime.combine(day, time(23, 59), tzinfo=now.tzinfo).astimezone(UTC)


@router.post("/telegram/webhook/{secret}", include_in_schema=False)
async def telegram_webhook(
    secret: str,
    update: dict[str, Any],
    session: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    settings = get_settings()
    if not settings.telegram_webhook_secret or not secrets.compare_digest(
        secret, settings.telegram_webhook_secret
    ):
        raise HTTPException(status_code=404, detail="Not found")
    callback = update.get("callback_query") or {}
    if callback.get("id"):
        await asyncio.to_thread(
            _telegram_request, "answerCallbackQuery", {"callback_query_id": callback["id"]}
        )
    message = update.get("message") or {}
    text = str(message.get("text") or "")
    chat = message.get("chat") or (callback.get("message") or {}).get("chat") or {}
    sender = callback.get("from") or message.get("from") or {}
    if "id" not in chat:
        return {"ok": True}
    chat_id = str(chat["id"])
    actor_chat_id = str(sender.get("id") or chat_id)

    if text.startswith("/start "):
        if chat.get("type") in {"group", "supergroup", "channel"}:
            return {"ok": True}
        code = text.split(maxsplit=1)[1].strip()
        link = await session.scalar(select(TelegramLinkCode).where(TelegramLinkCode.code == code))
        if link is None or link.expires_at < utcnow():
            await asyncio.to_thread(_send_telegram, chat_id, "Ссылка устарела. Создайте новую в Elite Task.")
            return {"ok": True}
        await session.execute(
            delete(TelegramSubscription).where(
                (TelegramSubscription.user_id == link.user_id)
                | (TelegramSubscription.chat_id == chat_id)
            )
        )
        session.add(
            TelegramSubscription(
                user_id=link.user_id,
                chat_id=chat_id,
                username=chat.get("username"),
            )
        )
        await session.delete(link)
        await session.commit()
        await asyncio.to_thread(
            _send_telegram,
            chat_id,
            "Elite Task подключён. Уведомления включены. Руководители могут назначать задачи командой /newtask.",
        )
        return {"ok": True}

    linked = await _linked_user(session, actor_chat_id)
    if linked is None:
        await asyncio.to_thread(_send_telegram, chat_id, "Сначала подключите Telegram в настройках Elite Task.")
        return {"ok": True}
    _, actor = linked
    command = text.split(maxsplit=1)[0].split("@", 1)[0].lower() if text else ""
    if command == "/testers_here":
        if actor.organization_id != 1 or actor.role not in (UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER):
            await asyncio.to_thread(
                _send_telegram,
                actor_chat_id,
                "Получать заявки тестировщиков может только руководство.",
            )
            return {"ok": True}
        channel = await session.scalar(
            select(TelegramLeadChannel).where(
                TelegramLeadChannel.source == "tester_applications"
            )
        )
        if channel is None:
            channel = TelegramLeadChannel(
                source="tester_applications",
                chat_id=chat_id,
                message_thread_id=message.get("message_thread_id"),
                configured_by_id=actor.id,
            )
            session.add(channel)
        else:
            channel.chat_id = chat_id
            channel.message_thread_id = message.get("message_thread_id")
            channel.configured_by_id = actor.id
        await session.commit()
        await asyncio.to_thread(
            _send_telegram,
            chat_id,
            "Готово. Новые заявки на тестирование Elite Task будут приходить сюда.",
            None,
            channel.message_thread_id,
        )
        return {"ok": True}
    if command == "/leads_here":
        if actor.organization_id != 1 or actor.role not in (UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER):
            await asyncio.to_thread(
                _send_telegram,
                actor_chat_id,
                "Привязать группу заявок может только руководство.",
            )
            return {"ok": True}
        if chat.get("type") not in {"group", "supergroup"}:
            await asyncio.to_thread(
                _send_telegram,
                actor_chat_id,
                "Команду /leads_here нужно отправить в рабочей группе или теме.",
            )
            return {"ok": True}
        channel = await session.scalar(
            select(TelegramLeadChannel).where(TelegramLeadChannel.source == "manager_sl")
        )
        if channel is None:
            channel = TelegramLeadChannel(
                source="manager_sl",
                chat_id=chat_id,
                message_thread_id=message.get("message_thread_id"),
                configured_by_id=actor.id,
            )
            session.add(channel)
        else:
            channel.chat_id = chat_id
            channel.message_thread_id = message.get("message_thread_id")
            channel.configured_by_id = actor.id
        await session.commit()
        await asyncio.to_thread(
            _send_telegram,
            chat_id,
            "Готово. Новые заявки и недельные отчёты будут приходить сюда.",
            None,
            channel.message_thread_id,
        )
        pending = list(
            await session.scalars(
                select(ExternalLead)
                .where(
                    ExternalLead.source == "manager_sl",
                    ExternalLead.group_message_id.is_(None),
                )
                .order_by(ExternalLead.occurred_at.desc())
                .limit(20)
            )
        )
        for lead in reversed(pending):
            await _publish_lead(session, lead)
        return {"ok": True}
    if text == "/newtask":
        await _begin_task_wizard(session, actor, chat_id)
        return {"ok": True}
    if text == "/cancel":
        await session.execute(delete(TelegramDraft).where(TelegramDraft.user_id == actor.id))
        await session.commit()
        await asyncio.to_thread(_send_telegram, chat_id, "Действие отменено.")
        return {"ok": True}

    data = str(callback.get("data") or "")
    draft = await session.scalar(select(TelegramDraft).where(TelegramDraft.user_id == actor.id))
    if draft is not None and draft.expires_at < utcnow():
        await session.delete(draft)
        await session.commit()
        draft = None

    if data.startswith("lead:"):
        _, action, raw_id = data.split(":", 2)
        lead = await session.scalar(
            select(ExternalLead)
            .where(ExternalLead.id == int(raw_id))
            .with_for_update()
        )
        if lead is None:
            await asyncio.to_thread(_send_telegram, actor_chat_id, "Заявка больше недоступна.")
            return {"ok": True}
        if action == "noop":
            return {"ok": True}
        if actor.organization_id != 1 or actor.role == UserRole.PERSONAL:
            await asyncio.to_thread(
                _send_telegram,
                actor_chat_id,
                "Личные аккаунты не могут брать корпоративные заявки.",
            )
            return {"ok": True}
        leadership = actor.role in (UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER)
        if action == "claim":
            if lead.claimed_by_id not in (None, actor.id):
                claimant = await session.get(User, lead.claimed_by_id)
                name = claimant.full_name if claimant else "другим менеджером"
                await asyncio.to_thread(
                    _send_telegram, actor_chat_id, f"Заявка уже закреплена: {name}."
                )
                return {"ok": True}
            try:
                await asyncio.to_thread(
                    _crm_request,
                    f"/api/v1/crm/integrations/elite-task/leads/{lead.external_id}/claim/",
                    {
                        "email": actor.email,
                        "full_name": actor.full_name,
                        "role": actor.role.value,
                        "telegram_user_id": sender.get("id"),
                    },
                )
                lead.claimed_by_id = actor.id
                lead.claimed_at = lead.claimed_at or utcnow()
                lead.status = "claimed"
                task = await _create_lead_task(session, lead, actor)
                await commit_and_notify(session)
            except Exception as exc:
                await session.rollback()
                await asyncio.to_thread(
                    _send_telegram,
                    actor_chat_id,
                    f"Не удалось взять заявку: {str(exc)[:300]}",
                )
                return {"ok": True}
            if lead.group_chat_id and lead.group_message_id:
                await asyncio.to_thread(
                    _edit_telegram,
                    lead.group_chat_id,
                    lead.group_message_id,
                    _lead_text(lead, actor),
                    _lead_buttons(lead, claimed=True),
                )
            await asyncio.to_thread(
                _send_telegram,
                actor_chat_id,
                f"Заявка закреплена за вами. Задача #{task.id} создана на 24 часа.",
            )
            return {"ok": True}
        if action == "processed":
            if lead.claimed_by_id is None:
                await asyncio.to_thread(
                    _send_telegram, actor_chat_id, "Сначала возьмите клиента в работу."
                )
                return {"ok": True}
            if lead.claimed_by_id != actor.id and not leadership:
                await asyncio.to_thread(
                    _send_telegram,
                    actor_chat_id,
                    "Завершить заявку может назначенный менеджер или руководство.",
                )
                return {"ok": True}
            try:
                await asyncio.to_thread(
                    _crm_request,
                    f"/api/v1/crm/integrations/elite-task/leads/{lead.external_id}/processed/",
                    {
                        "email": actor.email,
                        "full_name": actor.full_name,
                        "role": actor.role.value,
                        "telegram_user_id": sender.get("id"),
                    },
                )
                lead.status = "processed"
                lead.processed_at = lead.processed_at or utcnow()
                task = await session.get(Task, lead.task_id) if lead.task_id else None
                if task and task.status != TaskStatus.DONE:
                    creator = await session.get(User, task.creator_id)
                    author_only = task.parent_task_id is None and not can_close_root_task(actor, creator)
                    task.status = TaskStatus.REVIEW if author_only else TaskStatus.DONE
                    task.completed_at = None if author_only else utcnow()
                    task.updated_at = utcnow()
                    session.add(
                        ActivityLog(
                            task_id=task.id,
                            actor_id=actor.id,
                            action="task.completed_from_crm",
                            details={"external_lead_id": lead.external_id},
                        )
                    )
                await session.commit()
            except Exception as exc:
                await session.rollback()
                await asyncio.to_thread(
                    _send_telegram,
                    actor_chat_id,
                    f"Не удалось завершить заявку: {str(exc)[:300]}",
                )
                return {"ok": True}
            claimant = await session.get(User, lead.claimed_by_id)
            if lead.group_chat_id and lead.group_message_id:
                await asyncio.to_thread(
                    _edit_telegram,
                    lead.group_chat_id,
                    lead.group_message_id,
                    _lead_text(lead, claimant, processed=True),
                    None,
                )
            await asyncio.to_thread(
                _send_telegram,
                actor_chat_id,
                "Клиент отмечен обработанным. Задача завершена или отправлена автору на проверку.",
            )
            return {"ok": True}

    if data.startswith("task:"):
        _, action, raw_id = data.split(":", 2)
        task = await session.get(Task, int(raw_id))
        if task is None or not await is_task_participant(session, actor.id, task):
            await asyncio.to_thread(_send_telegram, chat_id, "Эта задача недоступна.")
            return {"ok": True}
        status = TaskStatus.IN_PROGRESS if action in ("take", "reason") else TaskStatus.DONE
        if action == "reason" or (task.due_at and task.due_at < utcnow() and not task.overdue_reason):
            await _save_draft(
                session, actor, chat_id, "overdue_reason", {"task_id": task.id, "action": action}
            )
            await asyncio.to_thread(_send_telegram, chat_id, "Срок уже прошёл. Напишите причину задержки одним сообщением.")
            return {"ok": True}
        creator = await session.get(User, task.creator_id)
        if status == TaskStatus.DONE and task.parent_task_id is None and not can_close_root_task(actor, creator):
            status = TaskStatus.REVIEW
        await update_task(task.id, TaskUpdate(status=status), actor, session)
        await asyncio.to_thread(_send_telegram, chat_id, "Статус задачи обновлён.")
        return {"ok": True}

    if data.startswith("new:"):
        if draft is None:
            await asyncio.to_thread(_send_telegram, chat_id, "Черновик устарел. Начните снова: /newtask")
            return {"ok": True}
        parts = data.split(":")
        action = parts[1]
        payload = dict(draft.payload or {})
        if action == "cancel":
            await session.delete(draft)
            await session.commit()
            await asyncio.to_thread(_send_telegram, chat_id, "Создание задачи отменено.")
        elif action == "people":
            await _show_assignee_picker(
                session,
                actor,
                chat_id,
                page=int(parts[2]),
                query=str(payload.get("assignee_query") or ""),
            )
        elif action == "search":
            await _save_draft(session, actor, chat_id, "assignee_search", payload)
            await asyncio.to_thread(
                _send_telegram,
                chat_id,
                "Введите имя или рабочую почту сотрудника одним сообщением.",
                [[("← К списку", "new:people:0"), ("Отмена", "new:cancel")]],
            )
        elif action == "assignee":
            assignee_id = int(parts[2])
            assignee = await session.get(User, assignee_id)
            if assignee is None or assignee.organization_id != actor.organization_id or not assignee.is_active:
                await asyncio.to_thread(_send_telegram, chat_id, "Сотрудник недоступен.")
                return {"ok": True}
            projects = list(
                await session.scalars(
                    select(Project)
                    .join(ProjectMember, ProjectMember.project_id == Project.id)
                    .where(
                        ProjectMember.user_id == assignee_id,
                        Project.is_archived.is_(False),
                        Project.is_personal.is_(False),
                    )
                    .order_by(Project.name)
                )
            )
            if not projects:
                await session.delete(draft)
                await session.commit()
                await asyncio.to_thread(
                    _send_telegram,
                    chat_id,
                    "У сотрудника нет доступных корпоративных проектов. Добавьте его в проект и начните снова.",
                )
                return {"ok": True}
            payload["assignee_id"] = assignee_id
            await _save_draft(session, actor, chat_id, "project", payload)
            await asyncio.to_thread(
                _send_telegram,
                chat_id,
                f"Исполнитель: {assignee.full_name}\nВыберите проект:",
                _button_rows([(item.name, f"new:project:{item.id}") for item in projects])
                + [[("← Сменить исполнителя", "new:people:0"), ("Отмена", "new:cancel")]],
            )
        elif action == "project":
            payload["project_id"] = int(parts[2])
            await _save_draft(session, actor, chat_id, "title", payload)
            await asyncio.to_thread(_send_telegram, chat_id, "Напишите текст задачи одним сообщением.")
        elif action == "due":
            offset = int(parts[2])
            try:
                timezone = ZoneInfo(actor.timezone)
            except Exception:
                timezone = ZoneInfo("UTC")
            due = datetime.combine(datetime.now(timezone).date() + timedelta(days=offset), time(18), timezone)
            payload["due_at"] = due.astimezone(UTC).isoformat()
            await _save_draft(session, actor, chat_id, "duration", payload)
            await asyncio.to_thread(_send_telegram, chat_id, "Укажите оценку: число минут или, например, «2 ч».")
        elif action == "confirm":
            assignee = await session.get(User, int(payload["assignee_id"]))
            project = await session.get(Project, int(payload["project_id"]))
            if assignee is None or project is None:
                await asyncio.to_thread(_send_telegram, chat_id, "Исполнитель или проект больше недоступен.")
                return {"ok": True}
            created = await create_task(
                TaskCreate(
                    project_id=project.id,
                    primary_assignee_id=assignee.id,
                    title=str(payload["title"]),
                    due_at=datetime.fromisoformat(str(payload["due_at"])),
                    estimate_minutes=int(payload["estimate_minutes"]),
                    tags=["telegram"],
                ),
                actor,
                session,
            )
            recipient = await session.scalar(
                select(TelegramSubscription).where(
                    TelegramSubscription.user_id == assignee.id,
                    TelegramSubscription.is_active.is_(True),
                )
            )
            await session.execute(delete(TelegramDraft).where(TelegramDraft.user_id == actor.id))
            await session.commit()
            suffix = "" if recipient else "\n\nTelegram исполнителя не подключён — уведомление доставлено в приложение."
            await asyncio.to_thread(_send_telegram, chat_id, f"Задача #{created.id} создана.{suffix}")
        return {"ok": True}

    if draft is None:
        # Free text creates a personal task; group conversations never create tasks.
        if text.strip() and not text.startswith("/") and chat.get("type") == "private":
            if not isinstance(update.get("update_id"), int):
                return {"ok": True}
            title, priority, due_at = parse_quick_task(text, local_now(actor))
            if len(title) < 2 or len(title) > 240:
                await asyncio.to_thread(_send_telegram, chat_id, "Название задачи должно содержать от 2 до 240 символов.")
                return {"ok": True}
            session.add(TelegramTaskReceipt(update_id=update["update_id"]))
            try:
                await session.flush()
            except IntegrityError:
                await session.rollback()
                return {"ok": True}
            project = await session.scalar(select(Project).where(
                Project.owner_id == actor.id, Project.is_personal.is_(True),
                Project.is_archived.is_(False), Project.parent_id.is_(None),
            ).order_by(Project.id))
            if project is None:
                project = Project(name="Задачи из Telegram", owner_id=actor.id,
                                  is_personal=True, organization_id=actor.organization_id)
                session.add(project)
                await session.flush()
                session.add(ProjectMember(project_id=project.id, user_id=actor.id))
                await session.flush()
            created = await create_task(TaskCreate(project_id=project.id, title=title,
                primary_assignee_id=actor.id, priority=priority, due_at=due_at, tags=["telegram"]), actor, session)
            await asyncio.to_thread(_send_telegram, chat_id, f"Задача #{created.id} создана: {created.title}")
        return {"ok": True}
    payload = dict(draft.payload or {})
    if draft.step == "assignee_search" and text.strip():
        await _show_assignee_picker(session, actor, chat_id, query=text.strip())
    elif draft.step == "title" and text.strip():
        payload["title"] = text.strip()[:240]
        await _save_draft(session, actor, chat_id, "deadline", payload)
        await asyncio.to_thread(
            _send_telegram,
            chat_id,
            "Укажите дедлайн в формате ДД.ММ.ГГГГ ЧЧ:ММ или выберите:",
            [[("Сегодня, 18:00", "new:due:0"), ("Завтра, 18:00", "new:due:1")]],
        )
    elif draft.step == "deadline":
        try:
            timezone = ZoneInfo(actor.timezone)
            due = datetime.strptime(text.strip(), "%d.%m.%Y %H:%M").replace(tzinfo=timezone)
            if due.astimezone(UTC) <= utcnow():
                raise ValueError
        except (ValueError, KeyError):
            await asyncio.to_thread(_send_telegram, chat_id, "Не понял дату. Пример: 10.11.2026 18:30")
            return {"ok": True}
        payload["due_at"] = due.astimezone(UTC).isoformat()
        await _save_draft(session, actor, chat_id, "duration", payload)
        await asyncio.to_thread(_send_telegram, chat_id, "Укажите оценку: число минут или, например, «2 ч».")
    elif draft.step == "duration":
        raw = text.strip().lower().replace(",", ".")
        try:
            minutes = round(float(raw.split()[0]) * 60) if "ч" in raw or "h" in raw else int(raw)
            if not 5 <= minutes <= 1440:
                raise ValueError
        except (ValueError, IndexError):
            await asyncio.to_thread(_send_telegram, chat_id, "Укажите от 5 до 1440 минут, например «90» или «2 ч».")
            return {"ok": True}
        payload["estimate_minutes"] = minutes
        assignee = await session.get(User, int(payload["assignee_id"]))
        project = await session.get(Project, int(payload["project_id"]))
        if assignee is None or project is None:
            return {"ok": True}
        await _save_draft(session, actor, chat_id, "confirm", payload)
        await asyncio.to_thread(
            _send_telegram,
            chat_id,
            _task_preview(payload, assignee, project),
            [[("Отправить", "new:confirm"), ("Отмена", "new:cancel")]],
        )
    elif draft.step == "overdue_reason" and len(text.strip()) >= 3:
        task_id = int(payload["task_id"])
        status = TaskStatus.IN_PROGRESS if payload["action"] in ("take", "reason") else TaskStatus.DONE
        task = await session.get(Task, task_id)
        creator = await session.get(User, task.creator_id) if task else None
        if status == TaskStatus.DONE and task and task.parent_task_id is None and not can_close_root_task(actor, creator):
            status = TaskStatus.REVIEW
        await update_task(task_id, TaskUpdate(status=status, overdue_reason=text.strip()), actor, session)
        await session.execute(delete(TelegramDraft).where(TelegramDraft.user_id == actor.id))
        await session.commit()
        await asyncio.to_thread(_send_telegram, chat_id, "Причина сохранена, статус задачи обновлён.")
    return {"ok": True}
