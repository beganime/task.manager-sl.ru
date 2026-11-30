from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user
from app.enums import TaskPriority, TaskStatus
from app.models import Project, Task, TaskCollaborator, TaskFavorite, TaskHidden, User, utcnow
from app.schemas import DashboardOut
from app.services.access import task_visibility_clause
from app.services.serializers import LIST_OPTIONS, task_list
from app.services.timeutils import day_bounds, local_today, week_start
from app.services.workload import calculate_user_workload

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

CLOSED = (TaskStatus.DONE, TaskStatus.CANCELLED)
PRIORITY_RANK = {
    TaskPriority.CRITICAL: 0,
    TaskPriority.HIGH: 1,
    TaskPriority.MEDIUM: 2,
    TaskPriority.LOW: 3,
}


@router.get("/my-day", response_model=DashboardOut)
async def my_day(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DashboardOut:
    now = utcnow()
    today = local_today(user)
    today_start, tomorrow = day_bounds(user, today)
    week_begin, _ = day_bounds(user, week_start(today))
    collaborator_tasks = select(TaskCollaborator.task_id).where(
        TaskCollaborator.user_id == user.id
    )
    mine = or_(Task.primary_assignee_id == user.id, Task.id.in_(collaborator_tasks))
    visible = task_visibility_clause(user)
    # Удалённые и скрытые задачи не попадают ни в счётчики, ни в приоритеты дня.
    hidden_tasks = select(TaskHidden.task_id).where(TaskHidden.user_id == user.id)

    def base(*columns):
        return (
            select(*columns)
            .join(Project, Project.id == Task.project_id)
            .where(
                mine,
                visible,
                Task.parent_task_id.is_(None),
                Task.deleted_at.is_(None),
                Task.id.notin_(hidden_tasks),
            )
        )

    async def count(*conditions) -> int:
        value = await session.scalar(base(func.count(Task.id)).where(*conditions))
        return int(value or 0)

    today_count = await count(Task.due_at >= today_start, Task.due_at < tomorrow)
    overdue = await count(Task.due_at < now, Task.status.notin_(CLOSED))
    waiting = await count(Task.status == TaskStatus.WAITING)
    # Раньше считалось по updated_at: любая правка старой задачи попадала в «сделано за неделю».
    done_this_week = await count(Task.status == TaskStatus.DONE, Task.completed_at >= week_begin)

    workload = await calculate_user_workload(session, user)

    favorite = (
        select(TaskFavorite.id)
        .where(TaskFavorite.task_id == Task.id, TaskFavorite.user_id == user.id)
        .exists()
    )
    candidates = list(
        await session.scalars(
            base(Task)
            .where(Task.status.notin_(CLOSED))
            .options(*LIST_OPTIONS)
            .order_by(favorite.desc(), Task.due_at.is_(None), Task.due_at.asc())
            .limit(30)
        )
    )
    favorites_first = await task_list(session, user, candidates)
    # Приоритет сортируем в Python: enum хранится строкой, и SQL-сортировка была алфавитной.
    favorites_first.sort(
        key=lambda item: (
            not item.is_favorite,
            item.due_at is None or item.due_at >= tomorrow,
            PRIORITY_RANK[item.priority],
            item.due_at or now + timedelta(days=36500),
        )
    )
    return DashboardOut(
        today=today_count,
        overdue=overdue,
        waiting=waiting,
        done_this_week=done_this_week,
        priorities=favorites_first[:3],
        local_date=today,
        timezone=user.timezone,
        workload=workload,
    )
