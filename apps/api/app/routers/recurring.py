"""Повторяющиеся задачи: шаблоны с ежедневным/еженедельным запуском.

Материализация — в `materialize_due_templates`: вызывается фоновым циклом
приложения (см. app/main.py) и создаёт задачи по расписанию.
"""

import asyncio
import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal, get_session
from app.dependencies import get_current_user
from app.enums import NotificationKind, UserRole
from app.models import ActivityLog, Project, RecurringTaskTemplate, Task, User, utcnow
from app.schemas import RecurringTemplateCreate, RecurringTemplateOut
from app.services.access import (
    ensure_assignment_allowed,
    ensure_project_access,
    ensure_project_writable,
    is_company_manager,
    is_platform_admin,
)
from app.services.notifications import commit_and_notify, create_notification
from app.routers.tasks import set_tags

logger = logging.getLogger("elite_task.recurring")

router = APIRouter(prefix="/recurring", tags=["recurring"])

INTERVALS = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}
# Фоновый цикл проверяет шаблоны раз в 15 минут.
TICK_SECONDS = 15 * 60


def _ensure_can_manage(user: User) -> None:
    if not is_company_manager(user):
        raise HTTPException(
            status_code=403,
            detail="Повторяющиеся задачи настраивают руководитель, администратор или главный менеджер",
        )


@router.get("", response_model=list[RecurringTemplateOut])
async def list_templates(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[RecurringTemplateOut]:
    """Шаблоны проектов, доступных пользователю (руководство видит все свои)."""
    _ensure_can_manage(user)
    statement = select(RecurringTaskTemplate).where(RecurringTaskTemplate.is_active.is_(True))
    if user.organization_id is not None and not is_platform_admin(user):
        statement = statement.where(
            RecurringTaskTemplate.project_id.in_(
                select(Project.id).where(
                    (Project.organization_id == user.organization_id)
                    | (Project.organization_id.is_(None))
                )
            )
        )
    return list(await session.scalars(statement.order_by(RecurringTaskTemplate.next_run_at)))


@router.post("", response_model=RecurringTemplateOut, status_code=201)
async def create_template(
    payload: RecurringTemplateCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> RecurringTemplateOut:
    _ensure_can_manage(user)
    project = await ensure_project_access(session, user, payload.project_id)
    ensure_project_writable(project)
    for assignee_id in payload.assignee_ids:
        await ensure_assignment_allowed(session, user, project, assignee_id)
    template = RecurringTaskTemplate(
        project_id=payload.project_id,
        creator_id=user.id,
        title=payload.title.strip(),
        description=payload.description,
        priority=payload.priority,
        assignee_ids=payload.assignee_ids,
        estimate_minutes=payload.estimate_minutes,
        tags=payload.tags,
        interval=payload.interval,
        next_run_at=payload.next_run_at or utcnow(),
    )
    session.add(template)
    await session.commit()
    await session.refresh(template)
    return template


@router.delete("/{template_id}", status_code=204)
async def deactivate_template(
    template_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    _ensure_can_manage(user)
    template = await session.get(RecurringTaskTemplate, template_id)
    if template is None or not template.is_active:
        raise HTTPException(status_code=404, detail="Шаблон не найден")
    await ensure_project_access(session, user, template.project_id)
    template.is_active = False
    await session.commit()


async def materialize_due_templates(session: AsyncSession) -> int:
    """Создаёт задачи по шаблонам, у которых наступило время. Возвращает число запусков."""
    now = utcnow()
    templates = list(
        await session.scalars(
            select(RecurringTaskTemplate).where(
                RecurringTaskTemplate.is_active.is_(True),
                RecurringTaskTemplate.next_run_at <= now,
            )
        )
    )
    created_runs = 0
    for template in templates:
        # Догоняем все пропущенные запуски (сервер мог быть выключен).
        while template.next_run_at <= now:
            for assignee_id in template.assignee_ids:
                task = Task(
                    project_id=template.project_id,
                    creator_id=template.creator_id,
                    primary_assignee_id=assignee_id,
                    title=template.title,
                    description=template.description,
                    priority=template.priority,
                    due_at=template.next_run_at,
                    estimate_minutes=template.estimate_minutes,
                )
                session.add(task)
                await session.flush()
                await set_tags(session, task.id, template.tags)
                session.add(
                    ActivityLog(
                        task_id=task.id,
                        actor_id=template.creator_id,
                        action="task.created",
                        details={"assignee_id": assignee_id, "recurring_template_id": template.id},
                    )
                )
                if assignee_id != template.creator_id:
                    await create_notification(
                        session,
                        assignee_id,
                        NotificationKind.ASSIGNED,
                        "Повторяющаяся задача",
                        template.title,
                        task.id,
                    )
            template.next_run_at = template.next_run_at + INTERVALS.get(
                template.interval, timedelta(days=7)
            )
            created_runs += 1
    if created_runs:
        await commit_and_notify(session)
    return created_runs


async def recurring_loop() -> None:
    """Фоновый цикл: раз в TICK_SECONDS создаёт задачи по дозревшим шаблонам."""
    while True:
        await asyncio.sleep(TICK_SECONDS)
        try:
            async with SessionLocal() as session:
                created = await materialize_due_templates(session)
                if created:
                    logger.info("Создано запусков повторяющихся задач: %s", created)
        except Exception:
            logger.exception("Ошибка фонового цикла повторяющихся задач")
