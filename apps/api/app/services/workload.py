from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import TaskStatus
from app.models import Project, Task, TaskCollaborator, User
from app.schemas import WorkloadOut
from app.services.access import task_visibility_clause
from app.services.ritual import ritual_minutes
from app.services.timeutils import day_bounds, local_today

CLOSED_STATUSES = (TaskStatus.DONE, TaskStatus.CANCELLED)
DEFAULT_TASK_MINUTES = 60


def _hours(minutes: int) -> str:
    hours, rest = divmod(max(minutes, 0), 60)
    return f"{hours} ч {rest:02d} мин" if rest else f"{hours} ч"


def build_workload(
    workday_minutes: int, ritual: int, estimates: list[int | None]
) -> WorkloadOut:
    capacity = max(workday_minutes - ritual, 0)
    planned = sum(value or DEFAULT_TASK_MINUTES for value in estimates)
    percent = round(planned / max(capacity, 1) * 100)
    overloaded = planned > capacity
    message = None
    if overloaded:
        message = (
            f"На сегодня запланировано {_hours(planned)}, а свободно {_hours(capacity)} "
            f"(рабочий день минус {ritual} мин ритуала). Перенесите часть дедлайнов."
        )
    return WorkloadOut(
        workday_minutes=workday_minutes,
        ritual_minutes=ritual,
        free_minutes=capacity,
        planned_minutes=planned,
        deadlines_today=len(estimates),
        overloaded=overloaded,
        percent=percent,
        message=message,
    )


async def calculate_user_workload(session: AsyncSession, user: User) -> WorkloadOut:
    today_start, tomorrow = day_bounds(user, local_today(user))
    collaborator_tasks = select(TaskCollaborator.task_id).where(
        TaskCollaborator.user_id == user.id
    )
    estimates = list(
        await session.scalars(
            select(Task.estimate_minutes)
            .join(Project, Project.id == Task.project_id)
            .where(
                or_(
                    Task.primary_assignee_id == user.id,
                    Task.id.in_(collaborator_tasks),
                ),
                task_visibility_clause(user),
                Task.parent_task_id.is_(None),
                Task.deleted_at.is_(None),
                Task.due_at >= today_start,
                Task.due_at < tomorrow,
                Task.status.notin_(CLOSED_STATUSES),
            )
        )
    )
    return build_workload(
        user.workday_minutes,
        await ritual_minutes(session, user),
        estimates,
    )
