from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_session
from app.dependencies import require_roles
from app.enums import CORPORATE_ROLES, NotificationKind, TaskPriority, TaskStatus, UserRole
from app.models import (
    ActivityLog,
    NotificationDelivery,
    Organization,
    OverloadReport,
    OverloadReportTask,
    Project,
    ProjectMember,
    PushToken,
    Task,
    TaskCollaborator,
    TaskProgress,
    TaskTag,
    TelegramSubscription,
    User,
    utcnow,
)
from app.realtime import manager as realtime_manager
from app.schemas import (
    AdminAnalyticsOut,
    AdminDistributionItem,
    AdminEmployeeAnalytics,
    AdminKpis,
    AdminOverloadAnalytics,
    AdminProjectAnalytics,
    AdminProjectCreate,
    AdminProjectOut,
    AdminProjectUpdate,
    AdminRecentTask,
    AdminTaskOut,
    AdminUserCreate,
    AdminUserOut,
    AdminUserUpdate,
    DeliveryOut,
    TaskCreate,
    TaskUpdate,
    TeamTelegramStatusOut,
    UserBrief,
)
from app.routers.sales import owner as platform_owner
from app.security import hash_password
from app.services.access import (
    ensure_assignment_allowed,
    ensure_no_parent_cycle,
    ensure_project_writable,
    is_platform_admin,
)
from app.services.notifications import commit_and_notify, create_notification
from app.services.workload import calculate_user_workload

router = APIRouter(prefix="/admin", tags=["admin-panel"])

ADMIN_ROLES = (UserRole.SUPERADMIN, UserRole.LEADER, UserRole.ADMIN)
CLOSED = (TaskStatus.DONE, TaskStatus.CANCELLED)
STATUS_LABELS = {
    TaskStatus.NEW: "Новые",
    TaskStatus.IN_PROGRESS: "В работе",
    TaskStatus.WAITING: "Ожидание",
    TaskStatus.REVIEW: "На проверке",
    TaskStatus.DONE: "Выполнены",
    TaskStatus.CANCELLED: "Отменены",
}
PRIORITY_LABELS = {
    TaskPriority.LOW: "Низкий",
    TaskPriority.MEDIUM: "Средний",
    TaskPriority.HIGH: "Высокий",
    TaskPriority.CRITICAL: "Критический",
}


def _ensure_leader_operation(actor: User, target_role: UserRole) -> None:
    if actor.role == UserRole.SUPERADMIN or actor.is_superadmin:
        return
    if target_role == UserRole.SUPERADMIN:
        raise HTTPException(
            status_code=403,
            detail="Роль суперадминистратора назначает только суперадминистратор платформы",
        )
    if actor.role == UserRole.ADMIN and target_role == UserRole.LEADER:
        raise HTTPException(status_code=403, detail="Только руководитель управляет ролью leader")


async def reserve_seat(session: AsyncSession, organization_id: int | None) -> None:
    org = await session.get(Organization, organization_id, with_for_update=True) if organization_id else None
    if not org:
        raise HTTPException(422, "Укажите компанию")
    if org.seat_limit is not None:
        used = await session.scalar(select(func.count(User.id)).where(User.organization_id == org.id, User.is_active.is_(True)))
        if used >= org.seat_limit:
            raise HTTPException(409, "Все места по договору заняты")


async def _validate_manager(session: AsyncSession, manager_id: int | None, organization_id: int | None) -> User | None:
    if manager_id is None:
        return None
    manager = await session.get(User, manager_id)
    if manager is None or manager.organization_id != organization_id or not manager.is_active or manager.role not in (
        UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER
    ):
        raise HTTPException(
            status_code=422,
            detail="Руководитель должен иметь роль leader, admin или chief_manager",
        )
    return manager


async def _validate_corporate_users(
    session: AsyncSession, user_ids: set[int]
) -> dict[int, User]:
    if not user_ids:
        return {}
    users = list(
        await session.scalars(
            select(User).where(
                User.id.in_(user_ids),
                User.is_active.is_(True),
                User.role.in_(CORPORATE_ROLES),
            )
        )
    )
    result = {user.id: user for user in users}
    if set(result) != user_ids:
        raise HTTPException(status_code=422, detail="Один или несколько сотрудников не найдены")
    return result


async def _task_counts_by_user(session: AsyncSession) -> dict[int, tuple[int, int, int]]:
    now = utcnow()
    rows = (
        await session.execute(
            select(
                Task.primary_assignee_id,
                func.count(Task.id),
                func.sum(case((Task.status.notin_(CLOSED), 1), else_=0)),
                func.sum(
                    case(
                        ((Task.due_at < now) & Task.status.notin_(CLOSED), 1),
                        else_=0,
                    )
                ),
            )
            .join(Project, Project.id == Task.project_id)
            .where(Project.is_personal.is_(False))
            .group_by(Task.primary_assignee_id)
        )
    ).all()
    return {
        user_id: (int(total or 0), int(open_count or 0), int(overdue or 0))
        for user_id, total, open_count, overdue in rows
    }


def _admin_user_out(user: User, counts: tuple[int, int, int] = (0, 0, 0)) -> AdminUserOut:
    return AdminUserOut(
        organization_id=user.organization_id,
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        manager_id=user.manager_id,
        workday_minutes=user.workday_minutes,
        created_at=user.created_at,
        total_tasks=counts[0],
        open_tasks=counts[1],
        overdue_tasks=counts[2],
    )


@router.get("/users", response_model=list[AdminUserOut])
async def list_admin_users(
    query: str | None = None,
    include_inactive: bool = True,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> list[AdminUserOut]:
    statement = select(User)
    # Админ/руководитель компании видит только свою компанию; суперадмин — всех.
    if not is_platform_admin(actor):
        statement = statement.where(
            User.organization_id == actor.organization_id
        )
    if not include_inactive:
        statement = statement.where(User.is_active.is_(True))
    if query:
        pattern = f"%{query.strip().lower()}%"
        statement = statement.where(
            or_(func.lower(User.full_name).like(pattern), func.lower(User.email).like(pattern))
        )
    users = list(await session.scalars(statement.order_by(User.is_active.desc(), User.full_name)))
    counts = await _task_counts_by_user(session)
    return [_admin_user_out(user, counts.get(user.id, (0, 0, 0))) for user in users]


@router.post("/users", response_model=AdminUserOut, status_code=201)
async def create_admin_user(
    payload: AdminUserCreate,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> AdminUserOut:
    if payload.role == UserRole.PERSONAL:
        raise HTTPException(status_code=422, detail="Личный аккаунт создаётся через регистрацию")
    if payload.role == UserRole.SUPERADMIN:
        raise HTTPException(403, "Владелец платформы уже назначен")
    _ensure_leader_operation(actor, payload.role)
    exists = await session.scalar(
        select(User.id).where(func.lower(User.email) == payload.email.lower())
    )
    if exists is not None:
        raise HTTPException(status_code=409, detail="Пользователь с такой почтой уже существует")
    if payload.role == UserRole.MANAGER and payload.manager_id is None:
        raise HTTPException(status_code=422, detail="Для сотрудника назначьте руководителя")
    # По умолчанию сотрудник создаётся в компании того, кто его заводит.
    # Суперадмин может явно указать компанию — это сценарий онбординга клиента.
    organization_id = actor.organization_id
    if payload.organization_id is not None:
        if not is_platform_admin(actor):
            raise HTTPException(status_code=403, detail="Указать компанию может только суперадминистратор")
        org_exists = await session.scalar(
            select(Organization.id).where(Organization.id == payload.organization_id)
        )
        if org_exists is None:
            raise HTTPException(status_code=404, detail="Компания не найдена")
        organization_id = payload.organization_id
    await _validate_manager(session, payload.manager_id, organization_id)
    await reserve_seat(session, organization_id)
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        manager_id=payload.manager_id if payload.role == UserRole.MANAGER else None,
        workday_minutes=payload.workday_minutes,
        timezone="UTC",
        organization_id=organization_id,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return _admin_user_out(user)


@router.patch("/users/{user_id}", response_model=AdminUserOut)
async def update_admin_user(
    user_id: int,
    payload: AdminUserUpdate,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> AdminUserOut:
    target = await session.get(User, user_id)
    if target is None or (not is_platform_admin(actor) and (target.organization_id != actor.organization_id or is_platform_admin(target))):
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    _ensure_leader_operation(actor, target.role)
    if (
        target.role == UserRole.PERSONAL
        and payload.role is not None
        and payload.role != UserRole.PERSONAL
    ):
        raise HTTPException(
            status_code=422,
            detail="Личный аккаунт нельзя переводить в корпоративный через админ-панель",
        )
    if payload.role == UserRole.SUPERADMIN or (is_platform_admin(target) and (payload.role is not None or payload.is_active is False or payload.email is not None)):
        raise HTTPException(403, "Учётная запись владельца защищена")
    if payload.is_active is True and not target.is_active:
        await reserve_seat(session, target.organization_id)
    if payload.role is not None:
        if payload.role == UserRole.PERSONAL:
            raise HTTPException(
                status_code=422,
                detail="Нельзя переводить сотрудника в личный аккаунт",
            )
        _ensure_leader_operation(actor, payload.role)
    if actor.id == target.id and (
        payload.role is not None or payload.is_active is False
    ):
        raise HTTPException(
            status_code=422,
            detail="Нельзя изменить собственную роль или отключить себя",
        )
    if payload.email is not None and payload.email.lower() != target.email.lower():
        exists = await session.scalar(
            select(User.id).where(
                func.lower(User.email) == payload.email.lower(),
                User.id != target.id,
            )
        )
        if exists is not None:
            raise HTTPException(
                status_code=409,
                detail="Пользователь с такой почтой уже существует",
            )
        target.email = payload.email.lower()
    if payload.full_name is not None:
        target.full_name = payload.full_name
    if payload.workday_minutes is not None:
        target.workday_minutes = payload.workday_minutes
    if payload.role is not None:
        target.role = payload.role
    if "manager_id" in payload.model_fields_set:
        await _validate_manager(session, payload.manager_id, target.organization_id)
        target.manager_id = payload.manager_id
    if target.role == UserRole.MANAGER and target.manager_id is None:
        raise HTTPException(status_code=422, detail="Для сотрудника назначьте руководителя")
    if target.role != UserRole.MANAGER:
        target.manager_id = None
    close_session = False
    if payload.password is not None:
        target.password_hash = hash_password(payload.password)
        target.token_version += 1
        close_session = True
    if payload.is_active is not None:
        target.is_active = payload.is_active
        if not target.is_active:
            target.token_version += 1
            await session.execute(delete(PushToken).where(PushToken.user_id == target.id))
            close_session = True
    await session.commit()
    await session.refresh(target)
    if close_session:
        await realtime_manager.close_user(target.id)
    counts = (await _task_counts_by_user(session)).get(target.id, (0, 0, 0))
    return _admin_user_out(target, counts)


@router.delete("/users/{user_id}", status_code=204)
async def deactivate_admin_user(
    user_id: int,
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> Response:
    target = await session.get(User, user_id)
    if target is None or (not is_platform_admin(actor) and (target.organization_id != actor.organization_id or is_platform_admin(target))):
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if target.id == actor.id or is_platform_admin(target):
        raise HTTPException(status_code=422, detail="Нельзя отключить собственный аккаунт")
    _ensure_leader_operation(actor, target.role)
    target.is_active = False
    target.token_version += 1
    await session.execute(delete(PushToken).where(PushToken.user_id == target.id))
    await session.commit()
    await realtime_manager.close_user(target.id)
    return Response(status_code=204)


async def _project_counts(session: AsyncSession) -> dict[int, tuple[int, int, int, int]]:
    now = utcnow()
    rows = (
        await session.execute(
            select(
                Task.project_id,
                func.count(Task.id),
                func.sum(case((Task.status.notin_(CLOSED), 1), else_=0)),
                func.sum(
                    case(((Task.due_at < now) & Task.status.notin_(CLOSED), 1), else_=0)
                ),
                func.sum(case((Task.status == TaskStatus.DONE, 1), else_=0)),
            )
            .join(Project, Project.id == Task.project_id)
            .where(Project.is_personal.is_(False))
            .group_by(Task.project_id)
        )
    ).all()
    return {
        project_id: (
            int(total or 0),
            int(open_count or 0),
            int(overdue or 0),
            int(done or 0),
        )
        for project_id, total, open_count, overdue, done in rows
    }


async def _admin_projects_out(
    session: AsyncSession, projects: list[Project]
) -> list[AdminProjectOut]:
    if not projects:
        return []
    project_ids = [project.id for project in projects]
    member_rows = (
        await session.execute(
            select(ProjectMember.project_id, ProjectMember.user_id).where(
                ProjectMember.project_id.in_(project_ids)
            )
        )
    ).all()
    members: dict[int, list[int]] = {project_id: [] for project_id in project_ids}
    for project_id, user_id in member_rows:
        members[project_id].append(user_id)
    owners = {
        user.id: user.full_name
        for user in list(
            await session.scalars(
                select(User).where(User.id.in_({project.owner_id for project in projects}))
            )
        )
    }
    counts = await _project_counts(session)
    result: list[AdminProjectOut] = []
    for project in projects:
        total, open_count, overdue, done = counts.get(project.id, (0, 0, 0, 0))
        result.append(
            AdminProjectOut(
                id=project.id,
                name=project.name,
                description=project.description,
                owner_id=project.owner_id,
                owner_name=owners.get(project.owner_id, "—"),
                member_ids=sorted(members[project.id]),
                is_archived=project.is_archived,
                color=project.color,
                total_tasks=total,
                open_tasks=open_count,
                overdue_tasks=overdue,
                completion_percent=round(done / max(total, 1) * 100),
                created_at=project.created_at,
                updated_at=project.updated_at,
            )
        )
    return result


@router.get("/projects", response_model=list[AdminProjectOut])
async def list_admin_projects(
    include_archived: bool = True,
    _: User = Depends(platform_owner),
    session: AsyncSession = Depends(get_session),
) -> list[AdminProjectOut]:
    statement = select(Project).where(Project.is_personal.is_(False))
    if not include_archived:
        statement = statement.where(Project.is_archived.is_(False))
    projects = list(await session.scalars(statement.order_by(Project.updated_at.desc())))
    return await _admin_projects_out(session, projects)


@router.post("/projects", response_model=AdminProjectOut, status_code=201)
async def create_admin_project(
    payload: AdminProjectCreate,
    _: User = Depends(platform_owner),
    session: AsyncSession = Depends(get_session),
) -> AdminProjectOut:
    member_ids = set(payload.member_ids) | {payload.owner_id}
    members = await _validate_corporate_users(session, member_ids)
    organization_id = members[payload.owner_id].organization_id
    if not organization_id or any(member.organization_id != organization_id for member in members.values()):
        raise HTTPException(422, "Участники должны принадлежать одной компании")
    project = Project(
        organization_id=organization_id,
        name=payload.name.strip(),
        description=payload.description,
        owner_id=payload.owner_id,
        is_personal=False,
        color=payload.color,
    )
    session.add(project)
    await session.flush()
    session.add_all(
        [ProjectMember(project_id=project.id, user_id=user_id) for user_id in member_ids]
    )
    await session.commit()
    await session.refresh(project)
    return (await _admin_projects_out(session, [project]))[0]


@router.patch("/projects/{project_id}", response_model=AdminProjectOut)
async def update_admin_project(
    project_id: int,
    payload: AdminProjectUpdate,
    _: User = Depends(platform_owner),
    session: AsyncSession = Depends(get_session),
) -> AdminProjectOut:
    project = await session.get(Project, project_id)
    if project is None or project.is_personal:
        raise HTTPException(status_code=404, detail="Корпоративный проект не найден")
    for field in ("name", "description", "color", "is_archived"):
        value = getattr(payload, field)
        if field in payload.model_fields_set and value is not None:
            setattr(project, field, value)
    owner_id = payload.owner_id if payload.owner_id is not None else project.owner_id
    if payload.owner_id is not None or payload.member_ids is not None:
        members = await _validate_corporate_users(session, set(payload.member_ids or []) | {owner_id})
        if any(member.organization_id != project.organization_id for member in members.values()):
            raise HTTPException(422, "Участники должны принадлежать компании проекта")
    if payload.owner_id is not None:
        project.owner_id = payload.owner_id
    if payload.member_ids is not None:
        member_ids = set(payload.member_ids) | {owner_id}
        await session.execute(
            delete(ProjectMember).where(ProjectMember.project_id == project.id)
        )
        session.add_all(
            [ProjectMember(project_id=project.id, user_id=user_id) for user_id in member_ids]
        )
    elif payload.owner_id is not None:
        owner_membership = await session.scalar(
            select(ProjectMember.id).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == payload.owner_id,
            )
        )
        if owner_membership is None:
            session.add(ProjectMember(project_id=project.id, user_id=payload.owner_id))
    project.updated_at = utcnow()
    await session.commit()
    await session.refresh(project)
    return (await _admin_projects_out(session, [project]))[0]


@router.delete("/projects/{project_id}", status_code=204)
async def archive_admin_project(
    project_id: int,
    _: User = Depends(platform_owner),
    session: AsyncSession = Depends(get_session),
) -> Response:
    project = await session.get(Project, project_id)
    if project is None or project.is_personal:
        raise HTTPException(status_code=404, detail="Корпоративный проект не найден")
    project.is_archived = True
    project.updated_at = utcnow()
    await session.commit()
    return Response(status_code=204)


TASK_ADMIN_OPTIONS = (
    selectinload(Task.project),
    selectinload(Task.creator),
    selectinload(Task.primary_assignee),
    selectinload(Task.tags),
)


def _admin_task_out(task: Task) -> AdminTaskOut:
    return AdminTaskOut(
        id=task.id,
        project_id=task.project_id,
        project_name=task.project.name,
        title=task.title,
        description=task.description,
        creator=UserBrief.model_validate(task.creator),
        primary_assignee=UserBrief.model_validate(task.primary_assignee),
        status=task.status,
        priority=task.priority,
        due_at=task.due_at,
        waiting_reason=task.waiting_reason,
        estimate_minutes=task.estimate_minutes,
        tags=[tag.name for tag in task.tags],
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


async def _set_task_tags(session: AsyncSession, task_id: int, tags: list[str]) -> None:
    await session.execute(delete(TaskTag).where(TaskTag.task_id == task_id))
    session.add_all([TaskTag(task_id=task_id, name=tag) for tag in tags])


@router.get("/tasks", response_model=list[AdminTaskOut])
async def list_admin_tasks(
    query: str | None = None,
    project_id: int | None = None,
    status: TaskStatus | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    _: User = Depends(platform_owner),
    session: AsyncSession = Depends(get_session),
) -> list[AdminTaskOut]:
    statement = (
        select(Task)
        .join(Project, Project.id == Task.project_id)
        .where(Project.is_personal.is_(False))
        .options(*TASK_ADMIN_OPTIONS)
    )
    if query:
        statement = statement.where(func.lower(Task.title).like(f"%{query.lower().strip()}%"))
    if project_id is not None:
        statement = statement.where(Task.project_id == project_id)
    if status is not None:
        statement = statement.where(Task.status == status)
    tasks = list(
        await session.scalars(statement.order_by(Task.updated_at.desc()).limit(limit))
    )
    return [_admin_task_out(task) for task in tasks]


@router.post("/tasks", response_model=AdminTaskOut, status_code=201)
async def create_admin_task(
    payload: TaskCreate,
    actor: User = Depends(platform_owner),
    session: AsyncSession = Depends(get_session),
) -> AdminTaskOut:
    project = await session.get(Project, payload.project_id)
    if project is None or project.is_personal:
        raise HTTPException(status_code=404, detail="Корпоративный проект не найден")
    ensure_project_writable(project)
    await ensure_assignment_allowed(session, actor, project, payload.primary_assignee_id)
    if payload.parent_task_id is not None:
        parent = await session.get(Task, payload.parent_task_id)
        if parent is None or parent.project_id != project.id:
            raise HTTPException(status_code=422, detail="Подзадача должна быть в том же проекте")
        await ensure_no_parent_cycle(session, None, parent.id)
    collaborator_ids = set(payload.collaborator_ids) - {payload.primary_assignee_id}
    for collaborator_id in collaborator_ids:
        await ensure_assignment_allowed(session, actor, project, collaborator_id)
    task = Task(
        project_id=project.id,
        parent_task_id=payload.parent_task_id,
        creator_id=actor.id,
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
    await _set_task_tags(session, task.id, payload.tags)
    session.add_all(
        [TaskCollaborator(task_id=task.id, user_id=user_id) for user_id in collaborator_ids]
    )
    session.add(
        ActivityLog(
            task_id=task.id,
            actor_id=actor.id,
            action="task.created.admin",
            details={"assignee_id": payload.primary_assignee_id},
        )
    )
    if task.primary_assignee_id != actor.id:
        await create_notification(
            session,
            task.primary_assignee_id,
            NotificationKind.ASSIGNED,
            "Назначена новая задача",
            task.title,
            task.id,
        )
    await commit_and_notify(session)
    loaded = await session.scalar(
        select(Task).where(Task.id == task.id).options(*TASK_ADMIN_OPTIONS)
    )
    assert loaded is not None
    return _admin_task_out(loaded)


@router.patch("/tasks/{task_id}", response_model=AdminTaskOut)
async def update_admin_task(
    task_id: int,
    payload: TaskUpdate,
    actor: User = Depends(platform_owner),
    session: AsyncSession = Depends(get_session),
) -> AdminTaskOut:
    task = await session.scalar(
        select(Task).where(Task.id == task_id).options(*TASK_ADMIN_OPTIONS)
    )
    if task is None or task.project.is_personal:
        raise HTTPException(status_code=404, detail="Корпоративная задача не найдена")
    ensure_project_writable(task.project)
    fields = set(payload.model_fields_set) - {"is_favorite"}
    previous_assignee_id = task.primary_assignee_id
    if "primary_assignee_id" in fields and payload.primary_assignee_id is not None:
        await ensure_assignment_allowed(session, actor, task.project, payload.primary_assignee_id)
    if "parent_task_id" in fields and payload.parent_task_id is not None:
        parent = await session.get(Task, payload.parent_task_id)
        if parent is None or parent.project_id != task.project_id:
            raise HTTPException(status_code=422, detail="Подзадача должна быть в том же проекте")
        await ensure_no_parent_cycle(session, task.id, parent.id)
    effective_status = payload.status if "status" in fields else task.status
    effective_reason = payload.waiting_reason if "waiting_reason" in fields else task.waiting_reason
    if effective_status == TaskStatus.WAITING and not (effective_reason or "").strip():
        raise HTTPException(status_code=422, detail="Для статуса ожидания укажите причину")
    changes: dict[str, object] = {}
    for field in (
        "title",
        "description",
        "primary_assignee_id",
        "parent_task_id",
        "due_at",
        "priority",
        "status",
        "waiting_reason",
        "estimate_minutes",
    ):
        if field in fields:
            value = getattr(payload, field)
            if getattr(task, field) != value:
                changes[field] = str(value)
                setattr(task, field, value)
    if "status" in changes:
        task.completed_at = utcnow() if task.status == TaskStatus.DONE else None
    if payload.tags is not None and "tags" in fields:
        await _set_task_tags(session, task.id, payload.tags)
        changes["tags"] = payload.tags
    if payload.collaborator_ids is not None and "collaborator_ids" in fields:
        collaborator_ids = set(payload.collaborator_ids) - {task.primary_assignee_id}
        for collaborator_id in collaborator_ids:
            await ensure_assignment_allowed(session, actor, task.project, collaborator_id)
        await session.execute(
            delete(TaskCollaborator).where(TaskCollaborator.task_id == task.id)
        )
        session.add_all(
            [TaskCollaborator(task_id=task.id, user_id=user_id) for user_id in collaborator_ids]
        )
        changes["collaborator_ids"] = sorted(collaborator_ids)
    if changes:
        task.updated_at = utcnow()
        session.add(
            ActivityLog(
                task_id=task.id,
                actor_id=actor.id,
                action="task.updated.admin",
                details=changes,
            )
        )
        if "primary_assignee_id" in changes and task.primary_assignee_id != actor.id:
            await create_notification(
                session,
                task.primary_assignee_id,
                NotificationKind.ASSIGNED,
                "Вам переназначена задача",
                task.title,
                task.id,
            )
        elif "status" in changes:
            recipients = {task.primary_assignee_id, task.creator_id} - {actor.id}
            for recipient in sorted(recipients):
                await create_notification(
                    session,
                    recipient,
                    NotificationKind.STATUS,
                    "Изменён статус задачи",
                    task.title,
                    task.id,
                )
    if previous_assignee_id != task.primary_assignee_id:
        await session.execute(
            delete(TaskCollaborator).where(
                TaskCollaborator.task_id == task.id,
                TaskCollaborator.user_id == task.primary_assignee_id,
            )
        )
    await commit_and_notify(session)
    loaded = await session.scalar(
        select(Task)
        .where(Task.id == task.id)
        .options(*TASK_ADMIN_OPTIONS)
        .execution_options(populate_existing=True)
    )
    assert loaded is not None
    return _admin_task_out(loaded)


@router.delete("/tasks/{task_id}", status_code=204)
async def cancel_admin_task(
    task_id: int,
    actor: User = Depends(platform_owner),
    session: AsyncSession = Depends(get_session),
) -> Response:
    task = await session.scalar(
        select(Task)
        .join(Project, Project.id == Task.project_id)
        .where(Task.id == task_id, Project.is_personal.is_(False))
        .options(selectinload(Task.project))
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Корпоративная задача не найдена")
    ensure_project_writable(task.project)
    task.status = TaskStatus.CANCELLED
    task.completed_at = None
    task.updated_at = utcnow()
    session.add(
        ActivityLog(
            task_id=task.id,
            actor_id=actor.id,
            action="task.cancelled.admin",
            details={},
        )
    )
    recipients = {task.primary_assignee_id, task.creator_id} - {actor.id}
    for recipient in sorted(recipients):
        await create_notification(
            session,
            recipient,
            NotificationKind.STATUS,
            "Задача отменена",
            task.title,
            task.id,
        )
    await commit_and_notify(session)
    return Response(status_code=204)


@router.get("/analytics", response_model=AdminAnalyticsOut)
async def admin_analytics(
    _: User = Depends(platform_owner),
    session: AsyncSession = Depends(get_session),
) -> AdminAnalyticsOut:
    now = utcnow()
    month_ago = now - timedelta(days=30)
    corporate_tasks = select(Task.id).join(Project).where(Project.is_personal.is_(False))
    total_tasks = int(
        await session.scalar(select(func.count()).select_from(corporate_tasks.subquery()))
        or 0
    )
    open_tasks = int(
        await session.scalar(
            select(func.count(Task.id))
            .join(Project)
            .where(Project.is_personal.is_(False), Task.status.notin_(CLOSED))
        )
        or 0
    )
    overdue_tasks = int(
        await session.scalar(
            select(func.count(Task.id))
            .join(Project)
            .where(
                Project.is_personal.is_(False),
                Task.status.notin_(CLOSED),
                Task.due_at < now,
            )
        )
        or 0
    )
    done_30d = int(
        await session.scalar(
            select(func.count(Task.id))
            .join(Project)
            .where(
                Project.is_personal.is_(False),
                Task.status == TaskStatus.DONE,
                Task.completed_at >= month_ago,
            )
        )
        or 0
    )
    status_rows = dict(
        (
            await session.execute(
                select(Task.status, func.count(Task.id))
                .join(Project)
                .where(Project.is_personal.is_(False))
                .group_by(Task.status)
            )
        ).all()
    )
    priority_rows = dict(
        (
            await session.execute(
                select(Task.priority, func.count(Task.id))
                .join(Project)
                .where(Project.is_personal.is_(False), Task.status.notin_(CLOSED))
                .group_by(Task.priority)
            )
        ).all()
    )

    employees = list(
        await session.scalars(
            select(User)
            .where(User.role == UserRole.MANAGER, User.is_active.is_(True))
            .order_by(User.full_name)
        )
    )
    user_counts = await _task_counts_by_user(session)
    done_rows = dict(
        (
            await session.execute(
                select(Task.primary_assignee_id, func.count(Task.id))
                .join(Project)
                .where(
                    Project.is_personal.is_(False),
                    Task.status == TaskStatus.DONE,
                    Task.completed_at >= month_ago,
                )
                .group_by(Task.primary_assignee_id)
            )
        ).all()
    )
    manager_ids = {employee.manager_id for employee in employees if employee.manager_id}
    manager_names = {
        manager.id: manager.full_name
        for manager in list(await session.scalars(select(User).where(User.id.in_(manager_ids))))
    }
    employee_analytics: list[AdminEmployeeAnalytics] = []
    for employee in employees:
        workload = await calculate_user_workload(session, employee)
        _, employee_open, employee_overdue = user_counts.get(employee.id, (0, 0, 0))
        employee_analytics.append(
            AdminEmployeeAnalytics(
                user=UserBrief.model_validate(employee),
                manager_name=manager_names.get(employee.manager_id),
                open_tasks=employee_open,
                overdue_tasks=employee_overdue,
                done_30d=int(done_rows.get(employee.id, 0)),
                planned_minutes=workload.planned_minutes,
                capacity_minutes=workload.free_minutes,
                workload_percent=workload.percent,
            )
        )

    projects = list(
        await session.scalars(
            select(Project).where(Project.is_personal.is_(False)).order_by(Project.name)
        )
    )
    project_counts = await _project_counts(session)
    project_analytics = []
    for project in projects:
        total, project_open, project_overdue, done = project_counts.get(project.id, (0, 0, 0, 0))
        project_analytics.append(
            AdminProjectAnalytics(
                id=project.id,
                name=project.name,
                color=project.color,
                total_tasks=total,
                open_tasks=project_open,
                overdue_tasks=project_overdue,
                completion_percent=round(done / max(total, 1) * 100),
            )
        )

    overloads = list(
        await session.scalars(
            select(OverloadReport)
            .options(
                selectinload(OverloadReport.employee),
                selectinload(OverloadReport.manager),
                selectinload(OverloadReport.tasks).selectinload(OverloadReportTask.task),
            )
            .order_by(OverloadReport.created_at.desc())
            .limit(10)
        )
    )
    overload_count = int(
        await session.scalar(
            select(func.count(OverloadReport.id)).where(OverloadReport.created_at >= month_ago)
        )
        or 0
    )
    recent_tasks = list(
        await session.scalars(
            select(Task)
            .join(Project)
            .where(
                Project.is_personal.is_(False),
                Task.deleted_at.is_(None),
            )
            .options(
                selectinload(Task.project),
                selectinload(Task.creator),
                selectinload(Task.primary_assignee),
            )
            .order_by(Task.created_at.desc())
            .limit(15)
        )
    )
    progress_by_task: dict[int, list[dict[str, int | str]]] = {
        task.id: [] for task in recent_tasks
    }
    if recent_tasks:
        progress_rows = await session.execute(
            select(TaskProgress.task_id, User.id, User.full_name, TaskProgress.count)
            .join(User, User.id == TaskProgress.user_id)
            .where(TaskProgress.task_id.in_([task.id for task in recent_tasks]))
            .order_by(TaskProgress.task_id, User.full_name)
        )
        for task_id, user_id, full_name, count in progress_rows:
            progress_by_task[task_id].append(
                {"user_id": user_id, "full_name": full_name, "count": count}
            )
    return AdminAnalyticsOut(
        generated_at=now,
        kpis=AdminKpis(
            users_total=int(await session.scalar(select(func.count(User.id))) or 0),
            active_employees=int(
                await session.scalar(
                    select(func.count(User.id)).where(
                        User.is_active.is_(True), User.role.in_(CORPORATE_ROLES)
                    )
                )
                or 0
            ),
            projects_active=int(
                await session.scalar(
                    select(func.count(Project.id)).where(
                        Project.is_personal.is_(False), Project.is_archived.is_(False)
                    )
                )
                or 0
            ),
            tasks_open=open_tasks,
            tasks_overdue=overdue_tasks,
            tasks_done_30d=done_30d,
            completion_percent=round(
                int(status_rows.get(TaskStatus.DONE, 0)) / max(total_tasks, 1) * 100
            ),
            overload_reports_30d=overload_count,
        ),
        statuses=[
            AdminDistributionItem(
                key=status.value,
                label=STATUS_LABELS[status],
                count=int(status_rows.get(status, 0)),
            )
            for status in TaskStatus
        ],
        priorities=[
            AdminDistributionItem(
                key=priority.value,
                label=PRIORITY_LABELS[priority],
                count=int(priority_rows.get(priority, 0)),
            )
            for priority in TaskPriority
        ],
        employees=employee_analytics,
        projects=project_analytics,
        recent_overloads=[
            AdminOverloadAnalytics(
                id=report.id,
                employee_name=report.employee.full_name,
                manager_name=report.manager.full_name,
                workload_percent=report.workload_percent,
                task_titles=[link.task.title for link in report.tasks],
                created_at=report.created_at,
            )
            for report in overloads
        ],
        recent_tasks=[
            AdminRecentTask(
                id=task.id,
                title=task.title,
                project_name=task.project.name,
                creator_name=task.creator.full_name,
                assignee_name=task.primary_assignee.full_name,
                status=task.status,
                created_at=task.created_at,
                total_progress=sum(
                    int(item["count"]) for item in progress_by_task[task.id]
                ),
                progress_by_employee=progress_by_task[task.id],
            )
            for task in recent_tasks
        ],
    )


@router.get("/push-deliveries", response_model=list[DeliveryOut])
async def push_deliveries(
    limit: int = Query(default=100, ge=1, le=500),
    user_id: int | None = None,
    status: str | None = Query(default=None, pattern="^(sent|failed|skipped)$"),
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> list[DeliveryOut]:
    """Журнал доставки уведомлений: когда отправлено, кому, дошло ли.

    Админ/руководитель видит журнал только своей компании, суперадмин — всех.
    """
    statement = (
        select(NotificationDelivery, User.full_name)
        .join(User, User.id == NotificationDelivery.user_id)
        .order_by(NotificationDelivery.created_at.desc())
        .limit(limit)
    )
    if not is_platform_admin(actor):
        statement = statement.where(User.organization_id == actor.organization_id)
    if user_id is not None:
        statement = statement.where(NotificationDelivery.user_id == user_id)
    if status is not None:
        statement = statement.where(NotificationDelivery.status == status)
    rows = (await session.execute(statement)).all()
    return [
        DeliveryOut(
            id=delivery.id,
            user_id=delivery.user_id,
            user_name=name,
            channel=delivery.channel,
            status=delivery.status,
            detail=delivery.detail,
            title=delivery.title,
            created_at=delivery.created_at,
        )
        for delivery, name in rows
    ]


@router.get("/telegram-status", response_model=list[TeamTelegramStatusOut])
async def telegram_status(
    actor: User = Depends(require_roles(*ADMIN_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> list[TeamTelegramStatusOut]:
    """Кто из корпоративной команды подключил Telegram-бота уведомлений."""
    statement = (
        select(User)
        .where(User.role.in_(CORPORATE_ROLES), User.is_active.is_(True))
        .order_by(User.full_name)
    )
    if not is_platform_admin(actor):
        statement = statement.where(
            User.organization_id == actor.organization_id
        )
    users = list(await session.scalars(statement))
    connected_ids = set(
        await session.scalars(
            select(TelegramSubscription.user_id).where(TelegramSubscription.is_active.is_(True))
        )
    )
    return [
        TeamTelegramStatusOut(
            user=UserBrief.model_validate(member),
            telegram_connected=member.id in connected_ids,
        )
        for member in users
    ]
