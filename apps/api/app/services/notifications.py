"""Уведомления: БД, WebSocket и фоновый Expo Push.

Раньше событие уходило в WebSocket до `commit`: если транзакция падала,
клиент получал уведомление, которого нет в БД. Теперь уведомления
копятся в `session.info` и рассылаются только после успешного commit
через `dispatch_pending_notifications`.
"""

import asyncio
import json
import logging
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.enums import NotificationKind
from app.models import (
    Notification,
    NotificationDelivery,
    Project,
    PushToken,
    Task,
    TelegramSubscription,
    User,
)
from app.realtime import manager

_PENDING_KEY = "pending_notifications"
EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
logger = logging.getLogger("elite_task.push")


def _log_delivery(
    session: AsyncSession,
    notification: Notification,
    channel: str,
    status: str,
    detail: str = "",
) -> None:
    """Строка в журнале доставки: кому, по какому каналу и с каким итогом."""
    session.add(
        NotificationDelivery(
            notification_id=notification.id,
            user_id=notification.user_id,
            channel=channel,
            status=status,
            detail=detail[:500],
            title=notification.title[:240],
        )
    )


def _post_expo(messages: list[dict[str, object]]) -> dict[str, object]:
    request = Request(
        EXPO_PUSH_URL,
        data=json.dumps(messages).encode("utf-8"),
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=8) as response:  # noqa: S310 - fixed trusted endpoint
        return json.loads(response.read().decode("utf-8"))


async def send_expo_push(session: AsyncSession, notification: Notification) -> None:
    tokens = list(
        await session.scalars(select(PushToken).where(PushToken.user_id == notification.user_id))
    )
    if not tokens:
        _log_delivery(session, notification, "expo", "skipped", "У пользователя нет push-токенов")
        return
    messages = [
        {
            "to": token.token,
            "title": notification.title,
            "body": notification.body or notification.title,
            "sound": "default",
            "channelId": "elite-task",
            "priority": "high",
            "data": {"notification_id": notification.id, "task_id": notification.task_id},
        }
        for token in tokens
    ]
    try:
        result = await asyncio.to_thread(_post_expo, messages)
    except Exception as exc:
        logger.exception("Не удалось отправить Expo Push")
        _log_delivery(session, notification, "expo", "failed", f"{type(exc).__name__}: {exc}")
        return
    receipts = result.get("data")
    if not isinstance(receipts, list):
        _log_delivery(session, notification, "expo", "failed", "Некорректный ответ Expo Push")
        return
    invalid = [
        token.token
        for token, receipt in zip(tokens, receipts, strict=False)
        if isinstance(receipt, dict)
        and isinstance(receipt.get("details"), dict)
        and receipt["details"].get("error") == "DeviceNotRegistered"
    ]
    delivered = len(tokens) - len(invalid)
    if delivered:
        _log_delivery(session, notification, "expo", "sent", f"Устройств: {delivered}")
    if invalid:
        _log_delivery(
            session, notification, "expo", "failed",
            f"DeviceNotRegistered: {len(invalid)} устройств(а) отключено",
        )
        await session.execute(delete(PushToken).where(PushToken.token.in_(invalid)))
        await session.commit()


def _post_telegram(
    chat_id: str, text: str, buttons: list[list[dict[str, str]]] | None = None
) -> None:
    token = get_settings().telegram_bot_token
    if not token:
        return
    request = Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps({
            "chat_id": chat_id,
            "text": text,
            **({"reply_markup": {"inline_keyboard": buttons}} if buttons else {}),
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=8):  # noqa: S310 - fixed Telegram API endpoint
        pass


async def send_telegram_notification(
    session: AsyncSession, notification: Notification
) -> None:
    if notification.kind == NotificationKind.CHAT:
        # Сообщения чата в Telegram не дублируем — только в приложении и push.
        return
    subscription = await session.scalar(
        select(TelegramSubscription).where(
            TelegramSubscription.user_id == notification.user_id,
            TelegramSubscription.is_active.is_(True),
        )
    )
    if subscription is None:
        _log_delivery(session, notification, "telegram", "skipped", "Telegram не подключён")
        return
    text = f"{notification.title}\n\n{notification.body}" if notification.body else notification.title
    if notification.task_id:
        text += f"\n\nЗадача #{notification.task_id}"
    buttons = None
    settings = get_settings()
    task_link = (
        f"{settings.web_app_url}?task={notification.task_id}" if notification.task_id else None
    )
    if notification.kind == NotificationKind.ASSIGNED and notification.task_id:
        task = await session.get(Task, notification.task_id)
        if task is not None:
            project = await session.get(Project, task.project_id)
            creator = await session.get(User, task.creator_id)
            assignee = await session.get(User, task.primary_assignee_id)
            recipient = await session.get(User, notification.user_id)
            due = "не задан"
            if task.due_at is not None:
                try:
                    zone = ZoneInfo(recipient.timezone if recipient else "UTC")
                except Exception:
                    zone = ZoneInfo("UTC")
                due = task.due_at.astimezone(zone).strftime("%d.%m.%Y %H:%M")
            estimate = f"{task.estimate_minutes} мин." if task.estimate_minutes else "не указана"
            text = (
                "Новая задача Elite Task\n\n"
                f"Исполнитель: {assignee.full_name if assignee else 'Не назначен'}\n"
                f"Проект: {project.name if project else 'Без проекта'}\n"
                f"Автор: {creator.full_name if creator else 'Руководитель'}\n"
                f"Задача: {task.title}\nСрок: {due}\nОценка: {estimate}\n\n"
                f"Задача #{task.id}"
            )
        buttons = [[
            {"text": "Берусь за работу", "callback_data": f"task:take:{notification.task_id}"},
            {"text": "Выполнено", "callback_data": f"task:done:{notification.task_id}"},
        ]]
    elif notification.kind == NotificationKind.OVERDUE and notification.task_id:
        buttons = [[{"text": "Указать причину", "callback_data": f"task:reason:{notification.task_id}"}]]
    if task_link:
        buttons = [*(buttons or []), [{"text": "Открыть задачу", "url": task_link}]]
    try:
        await asyncio.to_thread(_post_telegram, subscription.chat_id, text, buttons)
        _log_delivery(session, notification, "telegram", "sent")
    except Exception as exc:
        logger.exception("Не удалось отправить уведомление в Telegram")
        _log_delivery(session, notification, "telegram", "failed", f"{type(exc).__name__}: {exc}")


async def create_notification(
    session: AsyncSession,
    user_id: int,
    kind: NotificationKind,
    title: str,
    body: str = "",
    task_id: int | None = None,
    project_id: int | None = None,
) -> Notification:
    notification = Notification(
        user_id=user_id,
        task_id=task_id,
        project_id=project_id,
        kind=kind,
        title=title,
        body=body,
    )
    session.add(notification)
    pending: list[Notification] = session.info.setdefault(_PENDING_KEY, [])
    pending.append(notification)
    return notification


def discard_pending_notifications(session: AsyncSession) -> None:
    session.info.pop(_PENDING_KEY, None)


async def dispatch_pending_notifications(session: AsyncSession) -> None:
    """Вызывать строго после успешного `session.commit()`."""
    pending: list[Notification] = session.info.pop(_PENDING_KEY, [])
    for notification in pending:
        if notification.id is None:
            continue
        await manager.send(
            notification.user_id,
            {
                "event": "notification.created",
                "data": {
                    "id": notification.id,
                    "task_id": notification.task_id,
                    "project_id": notification.project_id,
                    "kind": notification.kind.value,
                    "title": notification.title,
                    "body": notification.body,
                    "is_read": False,
                    "created_at": notification.created_at.isoformat(),
                },
            },
        )
        await send_expo_push(session, notification)
        await send_telegram_notification(session, notification)
    # Строки журнала доставки добавлены в сессию уже после основного commit —
    # фиксируем их отдельным, чтобы панель видела факт отправки.
    if pending:
        await session.commit()


async def commit_and_notify(session: AsyncSession) -> None:
    try:
        await session.commit()
    except Exception:
        discard_pending_notifications(session)
        raise
    await dispatch_pending_notifications(session)
