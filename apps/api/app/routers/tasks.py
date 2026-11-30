from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import case, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user
from app.enums import NotificationKind, TaskPriority, TaskStatus, UserRole
from app.models import (
    ActivityLog,
    Attachment,
    ChecklistItem,
    Comment,
    OverloadReport,
    OverloadReportTask,
    Project,
    Task,
    TaskCollaborator,
    TaskFavorite,
    TaskFolderItem,
    TaskHidden,
    TaskNote,
    TaskProgress,
    TaskTag,
    User,
    utcnow,
)
from app.schemas import (
    AttachmentOut,
    AuthorEntry,
    BulkTaskCreate,
    ChecklistCreate,
    ChecklistOut,
    ChecklistUpdate,
    OverloadReportCreate,
    OverloadReportOut,
    TaskCreate,
    TaskListItem,
    TaskOut,
    TaskUpdate,
    TextCreate,
    UserBrief,
    VoiceTaskDraft,
    VoiceTaskParseRequest,
)
from app.services.access import (
    ensure_assignment_allowed,
    ensure_no_parent_cycle,
    ensure_project_access,
    ensure_project_tree_writable,
    ensure_task_access,
    ensure_task_deletable,
    ensure_task_editor,
    is_platform_admin,
    is_task_participant,
    task_visibility_clause,
)
from app.services.notifications import commit_and_notify, create_notification
from app.services.serializers import LIST_OPTIONS, task_detail_for, task_list
from app.services.timeutils import day_bounds, local_today
from app.services.uploads import resolve_storage_path, store_upload
from app.services.voice_parser import parse_voice_task
from app.services.workload import calculate_user_workload

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("/{task_id}/progress/{delta}", response_model=TaskOut)
async def update_personal_progress(task_id: int, delta: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> TaskOut:
    if delta not in (-1, 1):
        raise HTTPException(status_code=422, detail="Изменение счётчика доступно только на один шаг")
    task, _ = await ensure_task_access(session, user, task_id)
    if user.id not in {task.primary_assignee_id, task.creator_id} and not await is_task_participant(session, user.id, task):
        raise HTTPException(status_code=403, detail="Нет доступа к счётчику этой задачи")
    row = await session.scalar(select(TaskProgress).where(TaskProgress.task_id == task_id, TaskProgress.user_id == user.id).with_for_update())
    if row is None:
        row = TaskProgress(task_id=task_id, user_id=user.id, count=0)
        session.add(row)
    row.count = max(0, row.count + delta)
    row.updated_at = utcnow()
    await session.commit()
    return await task_detail_for(session, user, task_id)

CLOSED_STATUSES = (TaskStatus.DONE, TaskStatus.CANCELLED)
# Поля, которые менеджер может менять в назначенной ему корпоративной задаче.
MANAGER_EXECUTION_FIELDS = {
    "status", "waiting_reason", "overdue_reason", "is_favorite", "estimate_minutes"
}


def favorite_order(user: User):
    return (
        select(TaskFavorite.id)
        .where(TaskFavorite.task_id == Task.id, TaskFavorite.user_id == user.id)
        .exists()
        .desc()
    )


def _serialize(value: Any) -> Any:
    if hasattr(value, "value"):
        return value.value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


async def set_favorite(session: AsyncSession, user: User, task_id: int, value: bool) -> None:
    existing = await session.scalar(
        select(TaskFavorite).where(TaskFavorite.task_id == task_id, TaskFavorite.user_id == user.id)
    )
    if value and existing is None:
        session.add(TaskFavorite(task_id=task_id, user_id=user.id))
    elif not value and existing is not None:
        await session.delete(existing)


async def set_tags(session: AsyncSession, task_id: int, tags: list[str]) -> None:
    await session.execute(delete(TaskTag).where(TaskTag.task_id == task_id))
    session.add_all([TaskTag(task_id=task_id, name=name) for name in tags])


@router.get("", response_model=list[TaskListItem])
async def list_my_tasks(
    sort: str = Query(default="urgency", pattern="^(urgency|created|deadline)$"),
    view: str = Query(default="all", pattern="^(all|today|week|overdue|done|favorites|hidden)$"),
    folder: str = Query(default="all", pattern="^(all|unfiled|telegram|projects|[1-9][0-9]*)$"),
    project_id: int | None = None,
    status: TaskStatus | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[TaskListItem]:
    collaborator_task_ids = select(TaskCollaborator.task_id).where(
        TaskCollaborator.user_id == user.id
    )
    hidden_task_ids = select(TaskHidden.task_id).where(TaskHidden.user_id == user.id)
    statement = (
        select(Task)
        .join(Project, Project.id == Task.project_id)
        .where(
            Task.parent_task_id.is_(None),
            Task.deleted_at.is_(None),
            or_(
                Task.primary_assignee_id == user.id,
                Task.id.in_(collaborator_task_ids),
            ),
            task_visibility_clause(user),
        )
        .options(*LIST_OPTIONS)
    )
    filed = select(TaskFolderItem.task_id).where(TaskFolderItem.user_id == user.id)
    if folder == "unfiled":
        statement = statement.where(Task.id.notin_(filed))
    elif folder == "projects":
        statement = statement.where(Project.is_personal.is_(False))
    elif folder == "telegram":
        statement = statement.where(or_(
            Task.id.in_(select(TaskTag.task_id).where(TaskTag.name == "telegram")),
            (Project.is_personal.is_(True) & (Project.name == "Задачи из Telegram")),
        ))
    elif folder != "all":
        from app.routers.task_folders import own_folder
        await own_folder(int(folder), user, session)
        statement = statement.where(Task.id.in_(filed.where(TaskFolderItem.folder_id == int(folder))))
    # Скрытые задачи видны только в отдельном фильтре «Скрытые».
    if view == "hidden":
        statement = statement.where(Task.id.in_(hidden_task_ids))
    else:
        statement = statement.where(Task.id.notin_(hidden_task_ids))
    # «Сегодня» и «неделя» считаются в часовом поясе пользователя, а не по UTC.
    today = local_today(user)
    today_start, tomorrow = day_bounds(user, today)
    now = utcnow()
    if view == "today":
        statement = statement.where(Task.due_at >= today_start, Task.due_at < tomorrow)
    elif view == "week":
        week_end, _ = day_bounds(user, today + timedelta(days=7))
        statement = statement.where(Task.due_at >= today_start, Task.due_at < week_end)
    elif view == "overdue":
        statement = statement.where(Task.due_at < now, Task.status.notin_(CLOSED_STATUSES))
    elif view == "done":
        statement = statement.where(Task.status == TaskStatus.DONE)
    elif view == "favorites":
        statement = statement.where(
            Task.id.in_(select(TaskFavorite.task_id).where(TaskFavorite.user_id == user.id))
        )
    if project_id is not None:
        await ensure_project_access(session, user, project_id)
        statement = statement.where(Task.project_id == project_id)
    if status is not None:
        statement = statement.where(Task.status == status)
    tasks = list(
        await session.scalars(
            statement.order_by(*{
                "urgency": [case((Task.priority == TaskPriority.CRITICAL, 0), (Task.priority == TaskPriority.HIGH, 1), (Task.priority == TaskPriority.MEDIUM, 2), else_=3), Task.due_at.is_(None), Task.due_at.asc(), Task.id.desc()],
                "created": [Task.created_at.desc(), Task.id.desc()],
                "deadline": [Task.due_at.is_(None), Task.due_at.asc(), Task.id.desc()],
            }[sort]).limit(
                limit
            )
        )
    )
    return await task_list(session, user, tasks)


@router.post("", response_model=TaskOut, status_code=201)
async def create_task(
    payload: TaskCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TaskOut:
    project = await ensure_project_access(session, user, payload.project_id)
    if (
        not project.is_personal
        and user.role not in (UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER)
    ):
        # В корпоративных проектах задачи ставит только руководство;
        # в своих личных проектах задачу может создать любой участник.
        raise HTTPException(
            status_code=403,
            detail="Корпоративные задачи создают руководитель, администратор или главный менеджер",
        )
    await ensure_project_tree_writable(session, project)
    await ensure_assignment_allowed(session, user, project, payload.primary_assignee_id)
    if payload.parent_task_id:
        parent, _ = await ensure_task_access(session, user, payload.parent_task_id)
        if parent.project_id != payload.project_id:
            raise HTTPException(status_code=422, detail="Подзадача должна быть в том же проекте")
        if parent.parent_task_id is not None:
            raise HTTPException(status_code=422, detail="У подзадачи не может быть своих подзадач")
        await ensure_no_parent_cycle(session, None, parent.id)
    collaborator_ids = set(payload.collaborator_ids)
    for collaborator_id in collaborator_ids:
        await ensure_assignment_allowed(session, user, project, collaborator_id)
    task = Task(
        project_id=payload.project_id,
        parent_task_id=payload.parent_task_id,
        creator_id=user.id,
        primary_assignee_id=payload.primary_assignee_id,
        title=payload.title,
        description=payload.description,
        status=payload.status,
        priority=payload.priority,
        due_at=payload.due_at,
        waiting_reason=payload.waiting_reason,
        estimate_minutes=payload.estimate_minutes,
        completed_at=utcnow() if payload.status == TaskStatus.DONE else None,
    )
    session.add(task)
    await session.flush()
    await set_tags(session, task.id, payload.tags)
    session.add_all(
        [
            TaskCollaborator(task_id=task.id, user_id=collaborator_id)
            for collaborator_id in collaborator_ids
            if collaborator_id != payload.primary_assignee_id
        ]
    )
    session.add(
        ActivityLog(
            task_id=task.id,
            actor_id=user.id,
            action="task.created",
            details={"assignee_id": payload.primary_assignee_id},
        )
    )
    if payload.primary_assignee_id != user.id:
        await create_notification(
            session,
            payload.primary_assignee_id,
            NotificationKind.ASSIGNED,
            "Назначена новая задача",
            task.title,
            task.id,
        )
    await commit_and_notify(session)
    return await task_detail_for(session, user, task.id)


@router.post("/bulk", response_model=list[TaskListItem], status_code=201)
async def create_tasks_bulk(
    payload: BulkTaskCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[TaskListItem]:
    """Одна задача каждому выбранному исполнителю (массовая постановка)."""
    project = await ensure_project_access(session, user, payload.project_id)
    if (
        not project.is_personal
        and user.role not in (UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER)
    ):
        raise HTTPException(
            status_code=403,
            detail="Корпоративные задачи создают руководитель, администратор или главный менеджер",
        )
    await ensure_project_tree_writable(session, project)
    created: list[Task] = []
    for assignee_id in payload.assignee_ids:
        await ensure_assignment_allowed(session, user, project, assignee_id)
        task = Task(
            project_id=payload.project_id,
            creator_id=user.id,
            primary_assignee_id=assignee_id,
            title=payload.title,
            description=payload.description,
            priority=payload.priority,
            due_at=payload.due_at,
            estimate_minutes=payload.estimate_minutes,
        )
        session.add(task)
        await session.flush()
        await set_tags(session, task.id, payload.tags)
        session.add(
            ActivityLog(
                task_id=task.id,
                actor_id=user.id,
                action="task.created",
                details={"assignee_id": assignee_id, "bulk": True},
            )
        )
        if assignee_id != user.id:
            await create_notification(
                session,
                assignee_id,
                NotificationKind.ASSIGNED,
                "Назначена новая задача",
                task.title,
                task.id,
            )
        created.append(task)
    await commit_and_notify(session)
    created_ids = [task.id for task in created]
    fresh = list(
        await session.scalars(
            select(Task).where(Task.id.in_(created_ids)).options(*LIST_OPTIONS)
        )
    )
    fresh.sort(key=lambda task: created_ids.index(task.id))
    return await task_list(session, user, fresh)


@router.post("/voice-parse", response_model=VoiceTaskDraft)
async def voice_parse(
    payload: VoiceTaskParseRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> VoiceTaskDraft:
    project = await ensure_project_access(session, user, payload.project_id)
    await ensure_project_tree_writable(session, project)
    try:
        parsed = parse_voice_task(payload.text, local_today(user))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return VoiceTaskDraft(
        source_text=parsed.source_text,
        title=parsed.title,
        due_date=parsed.due_date,
        priority=parsed.priority,
        tags=parsed.tags,
        warnings=parsed.warnings,
    )


@router.post("/overload-report", response_model=OverloadReportOut, status_code=201)
async def create_overload_report(
    payload: OverloadReportCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> OverloadReportOut:
    if user.role != UserRole.MANAGER:
        raise HTTPException(status_code=403, detail="Сообщить о перегрузе может сотрудник компании")
    if user.manager_id is None:
        raise HTTPException(status_code=422, detail="Непосредственный руководитель не назначен")
    manager = await session.get(User, user.manager_id)
    if manager is None or not manager.is_active or manager.role not in (
        UserRole.LEADER,
        UserRole.ADMIN,
        UserRole.CHIEF_MANAGER,
    ):
        raise HTTPException(status_code=422, detail="Назначенный руководитель недоступен")

    today_start, tomorrow = day_bounds(user, local_today(user))
    collaborator_task_ids = select(TaskCollaborator.task_id).where(
        TaskCollaborator.user_id == user.id
    )
    tasks = list(
        await session.scalars(
            select(Task)
            .join(Project, Project.id == Task.project_id)
            .where(
                Task.id.in_(payload.task_ids),
                or_(
                    Task.primary_assignee_id == user.id,
                    Task.id.in_(collaborator_task_ids),
                ),
                task_visibility_clause(user),
                Task.deleted_at.is_(None),
                Task.status.notin_(CLOSED_STATUSES),
                Task.due_at >= today_start,
                Task.due_at < tomorrow,
            )
            .options(*LIST_OPTIONS)
        )
    )
    if {task.id for task in tasks} != set(payload.task_ids):
        raise HTTPException(
            status_code=422,
            detail="Выберите 1–2 доступные незавершённые задачи со сроком сегодня",
        )
    tasks.sort(key=lambda item: payload.task_ids.index(item.id))
    workload = await calculate_user_workload(session, user)
    report = OverloadReport(
        employee_id=user.id,
        manager_id=manager.id,
        workload_percent=workload.percent,
        planned_minutes=workload.planned_minutes,
        capacity_minutes=workload.free_minutes,
    )
    session.add(report)
    await session.flush()
    session.add_all(
        [OverloadReportTask(report_id=report.id, task_id=task.id) for task in tasks]
    )
    titles = ", ".join(task.title for task in tasks)
    await create_notification(
        session,
        manager.id,
        NotificationKind.OVERLOAD,
        "Сотрудник сообщил о перегрузке",
        f"У {user.full_name} перегруз на {workload.percent}%. "
        f"Предложено перенести задачу: {titles}",
        tasks[0].id,
    )
    await commit_and_notify(session)
    return OverloadReportOut(
        id=report.id,
        manager=UserBrief.model_validate(manager),
        workload_percent=report.workload_percent,
        planned_minutes=report.planned_minutes,
        capacity_minutes=report.capacity_minutes,
        tasks=await task_list(session, user, tasks),
        created_at=report.created_at,
    )


@router.get("/{task_id}", response_model=TaskOut)
async def get_task(
    task_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TaskOut:
    await ensure_task_access(session, user, task_id)
    return await task_detail_for(session, user, task_id)


@router.get("/{task_id}/subtasks", response_model=list[TaskListItem])
async def list_subtasks(
    task_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[TaskListItem]:
    await ensure_task_access(session, user, task_id)
    tasks = list(
        await session.scalars(
            select(Task)
            .join(Project, Project.id == Task.project_id)
            .where(
                Task.parent_task_id == task_id,
                Task.deleted_at.is_(None),
                task_visibility_clause(user),
            )
            .options(*LIST_OPTIONS)
            .order_by(favorite_order(user), Task.due_at.is_(None), Task.due_at.asc())
        )
    )
    return await task_list(session, user, tasks)


@router.patch("/{task_id}", response_model=TaskOut)
async def update_task(
    task_id: int,
    payload: TaskUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TaskOut:
    task, project = await ensure_task_access(session, user, task_id)
    fields = set(payload.model_fields_set)
    # Check both current and resulting parent to prevent reparent-and-complete bypasses.
    effective_parent = payload.parent_task_id if "parent_task_id" in fields else task.parent_task_id
    if (payload.status == TaskStatus.DONE or "parent_task_id" in fields) and (task.parent_task_id is None or effective_parent is None):
        creator = await session.get(User, task.creator_id)
        if creator and creator.role in (UserRole.ADMIN, UserRole.LEADER) and user.id != task.creator_id and not is_platform_admin(user):
            raise HTTPException(status_code=403, detail="Основную задачу завершает только её автор. Отправьте её на проверку.")

    # Избранное — персональная отметка, её можно ставить даже в архивном проекте.
    if "is_favorite" in fields and payload.is_favorite is not None:
        await set_favorite(session, user, task.id, payload.is_favorite)
    fields.discard("is_favorite")

    if fields:
        await ensure_project_tree_writable(session, project)

    restricted = not is_platform_admin(user) and user.role not in (UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER) and not (
        user.role == UserRole.MANAGER and project.is_personal and task.creator_id == user.id
    )
    if restricted:
        if fields - MANAGER_EXECUTION_FIELDS:
            raise HTTPException(
                status_code=403,
                detail="В назначенной задаче менеджер меняет только выполнение",
            )
        if not await is_task_participant(session, user.id, task):
            raise HTTPException(status_code=403, detail="Изменять задачу может участник задачи")

    if "primary_assignee_id" in fields and payload.primary_assignee_id is not None:
        await ensure_assignment_allowed(session, user, project, payload.primary_assignee_id)

    if "parent_task_id" in fields and payload.parent_task_id is not None:
        parent, _ = await ensure_task_access(session, user, payload.parent_task_id)
        if parent.project_id != task.project_id:
            raise HTTPException(status_code=422, detail="Подзадача должна быть в том же проекте")
        if parent.parent_task_id is not None:
            raise HTTPException(status_code=422, detail="У подзадачи не может быть своих подзадач")
        await ensure_no_parent_cycle(session, task.id, parent.id)

    effective_status = payload.status if "status" in fields else task.status
    effective_reason = payload.waiting_reason if "waiting_reason" in fields else task.waiting_reason
    if effective_status == TaskStatus.WAITING and not (effective_reason or "").strip():
        raise HTTPException(status_code=422, detail="Для статуса ожидания укажите причину")

    if (
        task.due_at is not None
        and task.due_at < utcnow()
        and task.status not in CLOSED_STATUSES
        and user.id == task.primary_assignee_id
        and fields
        and fields != {"is_favorite"}
        and not ((payload.overdue_reason or task.overdue_reason or "").strip())
    ):
        raise HTTPException(status_code=422, detail="Укажите причину задержки просроченной задачи")

    changes: dict[str, dict[str, object]] = {}
    for field in (
        "title",
        "description",
        "primary_assignee_id",
        "parent_task_id",
        "due_at",
        "priority",
        "status",
        "waiting_reason",
        "overdue_reason",
        "estimate_minutes",
    ):
        if field in fields:
            old_value = getattr(task, field)
            new_value = getattr(payload, field)
            if old_value != new_value:
                changes[field] = {"from": _serialize(old_value), "to": _serialize(new_value)}
                setattr(task, field, new_value)

    if "overdue_reason" in changes:
        task.overdue_reason_updated_at = utcnow()
    if "due_at" in changes and (task.due_at is None or task.due_at > utcnow()):
        task.overdue_prompted_at = None
        task.overdue_reason = None
        task.overdue_reason_updated_at = None

    if "status" in changes:
        # Точное время завершения — для честной статистики «сделано за неделю».
        task.completed_at = utcnow() if task.status == TaskStatus.DONE else None

    if "collaborator_ids" in fields and payload.collaborator_ids is not None:
        collaborator_ids = set(payload.collaborator_ids)
        for collaborator_id in collaborator_ids:
            await ensure_assignment_allowed(session, user, project, collaborator_id)
        current_ids = set(
            await session.scalars(
                select(TaskCollaborator.user_id).where(TaskCollaborator.task_id == task.id)
            )
        )
        target_ids = {item for item in collaborator_ids if item != task.primary_assignee_id}
        if current_ids != target_ids:
            await session.execute(
                delete(TaskCollaborator).where(TaskCollaborator.task_id == task.id)
            )
            session.add_all(
                [TaskCollaborator(task_id=task.id, user_id=item) for item in sorted(target_ids)]
            )
            changes["collaborator_ids"] = {"from": sorted(current_ids), "to": sorted(target_ids)}

    if "tags" in fields and payload.tags is not None:
        current_tags = set(
            await session.scalars(select(TaskTag.name).where(TaskTag.task_id == task.id))
        )
        target_tags = set(payload.tags)
        if current_tags != target_tags:
            await set_tags(session, task.id, payload.tags)
            changes["tags"] = {"from": sorted(current_tags), "to": payload.tags}

    if changes:
        task.updated_at = utcnow()
        session.add(
            ActivityLog(
                task_id=task.id,
                actor_id=user.id,
                action="task.updated",
                details=changes,
            )
        )
        if "primary_assignee_id" in changes and task.primary_assignee_id != user.id:
            await create_notification(
                session,
                task.primary_assignee_id,
                NotificationKind.ASSIGNED,
                "Вам переназначена задача",
                task.title,
                task.id,
            )
        elif "status" in changes:
            recipients = {task.primary_assignee_id, task.creator_id} - {user.id}
            for recipient in sorted(recipients):
                await create_notification(
                    session,
                    recipient,
                    NotificationKind.STATUS,
                    "Изменён статус задачи",
                    task.title,
                    task.id,
                )
    await commit_and_notify(session)
    return await task_detail_for(session, user, task.id)


@router.delete("/{task_id}", status_code=204)
async def delete_task(
    task_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Мягкое удаление: задача пропадает у всех, восстановление только через БД."""
    task, project = await ensure_task_access(session, user, task_id)
    await ensure_task_deletable(session, user, task, project)
    now = utcnow()
    task.deleted_at = now
    task.updated_at = now
    # Подзадачи удаляются вместе с родительской.
    children = list(
        await session.scalars(select(Task).where(Task.parent_task_id == task.id, Task.deleted_at.is_(None)))
    )
    for child in children:
        child.deleted_at = now
        child.updated_at = now
    session.add(
        ActivityLog(
            task_id=task.id,
            actor_id=user.id,
            action="task.deleted",
            details={"subtasks_deleted": len(children)},
        )
    )
    await commit_and_notify(session)


@router.post("/{task_id}/hide", status_code=204)
async def hide_task(
    task_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Персональное скрытие: задача уходит из «Моих задач» и «Моего дня» только у этого пользователя."""
    task, _ = await ensure_task_access(session, user, task_id)
    existing = await session.scalar(
        select(TaskHidden).where(TaskHidden.task_id == task.id, TaskHidden.user_id == user.id)
    )
    if existing is None:
        session.add(TaskHidden(task_id=task.id, user_id=user.id))
        await session.commit()


@router.post("/{task_id}/unhide", status_code=204)
async def unhide_task(
    task_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    task, _ = await ensure_task_access(session, user, task_id)
    existing = await session.scalar(
        select(TaskHidden).where(TaskHidden.task_id == task.id, TaskHidden.user_id == user.id)
    )
    if existing is not None:
        await session.delete(existing)
        await session.commit()


@router.post("/{task_id}/checklist", response_model=ChecklistOut, status_code=201)
async def add_checklist_item(
    task_id: int,
    payload: ChecklistCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChecklistOut:
    task, project = await ensure_task_access(session, user, task_id)
    await ensure_task_editor(session, user, task, project)
    item = ChecklistItem(task_id=task.id, title=payload.title.strip(), position=payload.position)
    session.add(item)
    task.updated_at = utcnow()
    await session.commit()
    await session.refresh(item)
    return ChecklistOut.model_validate(item)


@router.patch("/{task_id}/checklist/{item_id}", response_model=ChecklistOut)
async def update_checklist_item(
    task_id: int,
    item_id: int,
    payload: ChecklistUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChecklistOut:
    task, project = await ensure_task_access(session, user, task_id)
    await ensure_task_editor(session, user, task, project)
    item = await session.scalar(
        select(ChecklistItem).where(
            ChecklistItem.id == item_id,
            ChecklistItem.task_id == task_id,
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="Пункт чек-листа не найден")
    for field in payload.model_fields_set:
        setattr(item, field, getattr(payload, field))
    task.updated_at = utcnow()
    await session.commit()
    await session.refresh(item)
    return ChecklistOut.model_validate(item)


@router.delete("/{task_id}/checklist/{item_id}", status_code=204)
async def delete_checklist_item(
    task_id: int,
    item_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    task, project = await ensure_task_access(session, user, task_id)
    await ensure_task_editor(session, user, task, project)
    result = await session.execute(
        delete(ChecklistItem).where(ChecklistItem.id == item_id, ChecklistItem.task_id == task_id)
    )
    if not result.rowcount:  # type: ignore[attr-defined]
        raise HTTPException(status_code=404, detail="Пункт чек-листа не найден")
    task.updated_at = utcnow()
    await session.commit()


@router.post("/{task_id}/notes", response_model=AuthorEntry, status_code=201)
async def add_note(
    task_id: int,
    payload: TextCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AuthorEntry:
    task, project = await ensure_task_access(session, user, task_id)
    await ensure_task_editor(session, user, task, project)
    note = TaskNote(task_id=task.id, author_id=user.id, body=payload.body)
    session.add(note)
    task.updated_at = utcnow()
    await session.commit()
    await session.refresh(note)
    return AuthorEntry(id=note.id, body=note.body, author=user, created_at=note.created_at)


@router.post("/{task_id}/comments", response_model=AuthorEntry, status_code=201)
async def add_comment(
    task_id: int,
    payload: TextCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AuthorEntry:
    task, project = await ensure_task_access(session, user, task_id)
    await ensure_project_tree_writable(session, project)
    comment = Comment(task_id=task.id, author_id=user.id, body=payload.body)
    session.add(comment)
    task.updated_at = utcnow()
    recipients = {task.primary_assignee_id, task.creator_id} - {user.id}
    for recipient in sorted(recipients):
        await create_notification(
            session,
            recipient,
            NotificationKind.COMMENT,
            "Новый комментарий",
            task.title,
            task.id,
        )
    await commit_and_notify(session)
    await session.refresh(comment)
    return AuthorEntry(id=comment.id, body=comment.body, author=user, created_at=comment.created_at)


@router.post("/{task_id}/attachments", response_model=AttachmentOut, status_code=201)
async def upload_attachment(
    task_id: int,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AttachmentOut:
    task, project = await ensure_task_access(session, user, task_id)
    await ensure_task_editor(session, user, task, project)
    original_name, storage_name, content_type, size = await store_upload(file)
    attachment = Attachment(
        task_id=task.id,
        uploader_id=user.id,
        original_name=original_name,
        storage_name=storage_name,
        content_type=content_type,
        size=size,
    )
    session.add(attachment)
    task.updated_at = utcnow()
    try:
        await session.commit()
    except Exception:
        resolve_storage_path(storage_name).unlink(missing_ok=True)
        raise
    await session.refresh(attachment)
    return AttachmentOut.model_validate(attachment)


@router.get("/{task_id}/attachments/{attachment_id}")
async def download_attachment(
    task_id: int,
    attachment_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> FileResponse:
    await ensure_task_access(session, user, task_id)
    attachment = await session.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.task_id == task_id,
        )
    )
    if not attachment:
        raise HTTPException(status_code=404, detail="Файл не найден")
    path = resolve_storage_path(attachment.storage_name)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Файл отсутствует в хранилище")
    return FileResponse(
        path,
        media_type=attachment.content_type,
        filename=attachment.original_name,
        content_disposition_type="attachment",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, no-store",
        },
    )
