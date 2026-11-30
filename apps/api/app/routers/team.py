from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_roles
from app.enums import CORPORATE_ROLES, TaskStatus, UserRole
from app.models import Project, Task, TelegramSubscription, User, utcnow
from app.schemas import (
    ManagerAssignment,
    PresenceEntry,
    TaskListItem,
    TeamMemberSummary,
    UserBrief,
    UserOut,
)
from app.services.access import is_platform_admin
from app.services.serializers import LIST_OPTIONS, task_list, user_out

router = APIRouter(prefix="/team", tags=["team"])

# Сотрудник «в сети», если его последняя активность была недавно.
ONLINE_WINDOW = timedelta(minutes=5)

# Статистика команды учитывает только корпоративные проекты: личные проекты
# сотрудников руководителю не видны.
CORPORATE_TASKS = select(Project.id).where(Project.is_personal.is_(False))


@router.get("/summary", response_model=list[TeamMemberSummary])
async def team_summary(
    viewer: User = Depends(require_roles(UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER)),
    session: AsyncSession = Depends(get_session),
) -> list[TeamMemberSummary]:
    now = utcnow()
    members_filter = [User.role == UserRole.MANAGER, User.is_active.is_(True)]
    if not is_platform_admin(viewer) and viewer.organization_id is not None:
        members_filter.append(
            or_(
                User.organization_id == viewer.organization_id,
                User.organization_id.is_(None),
            )
        )
    rows = (
        await session.execute(
            select(
                User,
                func.count(Task.id).label("total"),
                func.sum(case((Task.status == TaskStatus.IN_PROGRESS, 1), else_=0)).label(
                    "in_progress"
                ),
                func.sum(
                    case(
                        (
                            (Task.due_at < now)
                            & Task.status.notin_([TaskStatus.DONE, TaskStatus.CANCELLED]),
                            1,
                        ),
                        else_=0,
                    )
                ).label("overdue"),
                func.sum(case((Task.status == TaskStatus.WAITING, 1), else_=0)).label(
                    "waiting"
                ),
            )
            .outerjoin(
                Task,
                and_(
                    Task.primary_assignee_id == User.id,
                    Task.project_id.in_(CORPORATE_TASKS),
                ),
            )
            .where(*members_filter)
            .group_by(User.id)
            .order_by(User.full_name)
        )
    ).all()
    return [
        TeamMemberSummary(
            user=UserBrief.model_validate(user),
            total=int(total or 0),
            in_progress=int(in_progress or 0),
            overdue=int(overdue or 0),
            waiting=int(waiting or 0),
        )
        for user, total, in_progress, overdue, waiting in rows
    ]


@router.get("/presence", response_model=list[PresenceEntry])
async def team_presence(
    viewer: User = Depends(require_roles(UserRole.LEADER, UserRole.ADMIN)),
    session: AsyncSession = Depends(get_session),
) -> list[PresenceEntry]:
    """Активность сотрудников: кто сейчас в сети, кто когда был, кто подключил Telegram.

    Доступно только руководителю и администратору (главному менеджеру — нет).
    Суперадмин видит все компании, остальные — только свою.
    """
    statement = select(User).where(User.role.in_(CORPORATE_ROLES), User.is_active.is_(True))
    if not is_platform_admin(viewer) and viewer.organization_id is not None:
        statement = statement.where(
            or_(
                User.organization_id == viewer.organization_id,
                User.organization_id.is_(None),
            )
        )
    users = list(await session.scalars(statement.order_by(User.full_name)))
    connected_ids = set(
        await session.scalars(
            select(TelegramSubscription.user_id).where(TelegramSubscription.is_active.is_(True))
        )
    )
    # Открытые задачи по сотрудникам одним запросом.
    open_counts = dict(
        (await session.execute(
            select(Task.primary_assignee_id, func.count(Task.id))
            .where(
                Task.primary_assignee_id.in_([member.id for member in users] or [0]),
                Task.status.notin_([TaskStatus.DONE, TaskStatus.CANCELLED]),
                Task.deleted_at.is_(None),
            )
            .group_by(Task.primary_assignee_id)
        )).all()
    )
    now = utcnow()
    return [
        PresenceEntry(
            user=UserBrief.model_validate(member),
            last_seen_at=member.last_seen_at,
            online=member.last_seen_at is not None and now - member.last_seen_at <= ONLINE_WINDOW,
            telegram_connected=member.id in connected_ids,
            open_tasks=int(open_counts.get(member.id, 0)),
        )
        for member in users
    ]


@router.get("/{user_id}/tasks", response_model=list[TaskListItem])
async def team_member_tasks(
    user_id: int,
    # Задачи другого сотрудника смотрят только руководитель и администратор —
    # главному менеджеру и коллегам-менеджерам этот просмотр закрыт.
    viewer: User = Depends(require_roles(UserRole.LEADER, UserRole.ADMIN)),
    session: AsyncSession = Depends(get_session),
) -> list[TaskListItem]:
    member = await session.get(User, user_id)
    if member is None or member.role == UserRole.PERSONAL:
        raise HTTPException(status_code=404, detail="Сотрудник не найден")
    tasks = list(
        await session.scalars(
            select(Task)
            .where(
                Task.primary_assignee_id == user_id,
                Task.project_id.in_(CORPORATE_TASKS),
                Task.parent_task_id.is_(None),
                Task.deleted_at.is_(None),
            )
            .options(*LIST_OPTIONS)
            .order_by(Task.due_at.is_(None), Task.due_at.asc())
        )
    )
    return await task_list(session, viewer, tasks)


@router.patch("/{user_id}/manager", response_model=UserOut)
async def assign_manager(
    user_id: int,
    payload: ManagerAssignment,
    viewer: User = Depends(require_roles(UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER)),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    employee = await session.get(User, user_id)
    if employee is None or employee.role != UserRole.MANAGER:
        raise HTTPException(status_code=404, detail="Сотрудник не найден")
    if payload.manager_id is not None:
        manager = await session.get(User, payload.manager_id)
        if manager is None or not manager.is_active or manager.role not in (
            UserRole.LEADER,
            UserRole.ADMIN,
            UserRole.CHIEF_MANAGER,
        ):
            raise HTTPException(status_code=422, detail="Недоступный руководитель")
    employee.manager_id = payload.manager_id
    await session.commit()
    await session.refresh(employee)
    return user_out(employee, viewer)
