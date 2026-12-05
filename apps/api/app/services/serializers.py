from collections import defaultdict
from collections.abc import Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.enums import COMPANY_MANAGERS, UserRole
from app.models import (
    ActivityLog,
    Comment,
    Project,
    ProjectMember,
    ProjectMessage,
    Task,
    TaskCollaborator,
    TaskFavorite,
    TaskFolderItem,
    TaskHidden,
    TaskNote,
    TaskProgress,
    User,
)
from app.schemas import (
    ActivityOut,
    AttachmentOut,
    AuthorEntry,
    ChecklistOut,
    MeOut,
    MessageOut,
    OrganizationOut,
    ProjectOut,
    TaskListItem,
    TaskOut,
    UserBrief,
    UserOut,
)
from app.services.access import can_close_root_task

# Для списков грузим только то, что реально отображается в карточке.
LIST_OPTIONS = (
    selectinload(Task.project),
    selectinload(Task.primary_assignee),
    selectinload(Task.tags),
)

# Полная карточка задачи.
TASK_OPTIONS = (
    selectinload(Task.project),
    selectinload(Task.creator),
    selectinload(Task.primary_assignee),
    selectinload(Task.collaborators).selectinload(TaskCollaborator.user),
    selectinload(Task.checklist),
    selectinload(Task.notes).selectinload(TaskNote.author),
    selectinload(Task.comments).selectinload(Comment.author),
    selectinload(Task.activities).selectinload(ActivityLog.actor),
    selectinload(Task.attachments),
    selectinload(Task.tags),
)


async def load_task(session: AsyncSession, task_id: int) -> Task | None:
    return await session.scalar(
        select(Task)
        .where(Task.id == task_id)
        .options(*TASK_OPTIONS)
        .execution_options(populate_existing=True)
    )


async def favorite_ids(session: AsyncSession, user_id: int, task_ids: Iterable[int]) -> set[int]:
    ids = list(task_ids)
    if not ids:
        return set()
    return set(
        await session.scalars(
            select(TaskFavorite.task_id).where(
                TaskFavorite.user_id == user_id, TaskFavorite.task_id.in_(ids)
            )
        )
    )


async def hidden_ids(session: AsyncSession, user_id: int, task_ids: Iterable[int]) -> set[int]:
    ids = list(task_ids)
    if not ids:
        return set()
    return set(
        await session.scalars(
            select(TaskHidden.task_id).where(
                TaskHidden.user_id == user_id, TaskHidden.task_id.in_(ids)
            )
        )
    )


def task_list_item(
    task: Task, favorites: set[int] | None = None, hidden: set[int] | None = None
) -> TaskListItem:
    return TaskListItem(
        created_at=task.created_at,
        id=task.id,
        project_id=task.project_id,
        project_name=task.project.name,
        title=task.title,
        status=task.status,
        priority=task.priority,
        due_at=task.due_at,
        primary_assignee=UserBrief.model_validate(task.primary_assignee),
        is_favorite=task.id in (favorites or set()),
        is_hidden=task.id in (hidden or set()),
        estimate_minutes=task.estimate_minutes,
        completed_at=task.completed_at,
        updated_at=task.updated_at,
        tags=[item.name for item in task.tags],
    )


async def task_list(
    session: AsyncSession, viewer: User, tasks: Sequence[Task]
) -> list[TaskListItem]:
    ids = [task.id for task in tasks]
    favorites = await favorite_ids(session, viewer.id, ids)
    hidden = await hidden_ids(session, viewer.id, ids)
    folders = dict((await session.execute(select(TaskFolderItem.task_id, TaskFolderItem.folder_id).where(
        TaskFolderItem.user_id == viewer.id, TaskFolderItem.task_id.in_(ids)
    ))).all()) if ids else {}
    return [task_list_item(task, favorites, hidden).model_copy(update={"folder_id": folders.get(task.id)}) for task in tasks]


def task_detail(
    task: Task,
    is_favorite: bool = False,
    is_hidden: bool = False,
    my_progress_count: int = 0,
    progress_by_employee: list[dict[str, int | str]] | None = None,
) -> TaskOut:
    return TaskOut(
        id=task.id,
        project_id=task.project_id,
        project_name=task.project.name,
        parent_task_id=task.parent_task_id,
        creator=UserBrief.model_validate(task.creator),
        primary_assignee=UserBrief.model_validate(task.primary_assignee),
        collaborators=[UserBrief.model_validate(item.user) for item in task.collaborators],
        title=task.title,
        description=task.description,
        status=task.status,
        priority=task.priority,
        due_at=task.due_at,
        waiting_reason=task.waiting_reason,
        overdue_reason=task.overdue_reason,
        overdue_reason_updated_at=task.overdue_reason_updated_at,
        is_favorite=is_favorite,
        is_hidden=is_hidden,
        estimate_minutes=task.estimate_minutes,
        completed_at=task.completed_at,
        checklist=[ChecklistOut.model_validate(item) for item in task.checklist],
        notes=[
            AuthorEntry(id=item.id, body=item.body, author=item.author, created_at=item.created_at)
            for item in sorted(task.notes, key=lambda value: value.created_at, reverse=True)
        ],
        comments=[
            AuthorEntry(id=item.id, body=item.body, author=item.author, created_at=item.created_at)
            for item in sorted(task.comments, key=lambda value: value.created_at, reverse=True)
        ],
        activities=[
            ActivityOut(
                id=item.id,
                action=item.action,
                details=item.details,
                actor=item.actor,
                created_at=item.created_at,
            )
            for item in sorted(task.activities, key=lambda value: value.created_at, reverse=True)
        ],
        attachments=[AttachmentOut.model_validate(item) for item in task.attachments],
        created_at=task.created_at,
        updated_at=task.updated_at,
        tags=[item.name for item in task.tags],
        my_progress_count=my_progress_count,
        progress_by_employee=progress_by_employee or [],
    )


async def task_detail_for(session: AsyncSession, viewer: User, task_id: int) -> TaskOut:
    task = await load_task(session, task_id)
    assert task is not None
    favorites = await favorite_ids(session, viewer.id, [task_id])
    hidden = await hidden_ids(session, viewer.id, [task_id])
    own = await session.scalar(
        select(TaskProgress.count).where(
            TaskProgress.task_id == task_id,
            TaskProgress.user_id == viewer.id,
        )
    )
    breakdown: list[dict[str, int | str]] = []
    if viewer.role in COMPANY_MANAGERS:
        rows = await session.execute(
            select(TaskProgress.count, User.id, User.full_name)
            .join(User, User.id == TaskProgress.user_id)
            .where(TaskProgress.task_id == task_id)
            .order_by(User.full_name)
        )
        breakdown = [
            {"user_id": user_id, "full_name": full_name, "count": count}
            for count, user_id, full_name in rows
        ]
    return task_detail(task, task_id in favorites, task_id in hidden, own or 0, breakdown).model_copy(
        update={"can_close": task.parent_task_id is not None or can_close_root_task(viewer, task.creator)}
    )


def _project_out(project: Project, member_ids: list[int]) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        name=project.name,
        description=project.description,
        owner_id=project.owner_id,
        is_archived=project.is_archived,
        is_personal=project.is_personal,
        color=project.color,
        parent_id=project.parent_id,
        member_ids=member_ids,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


async def projects_out(session: AsyncSession, projects: Sequence[Project]) -> list[ProjectOut]:
    """Один запрос на участников всех проектов вместо N+1.

    У подпроектов своих участников нет — показываем участников корневого проекта.
    """
    if not projects:
        return []
    # Подгружаем цепочку родителей, чтобы найти корень каждого подпроекта.
    ancestors: dict[int, Project] = {}
    missing = {project.parent_id for project in projects if project.parent_id is not None}
    for _ in range(3):  # глубина дерева ограничена двумя уровнями
        if not missing:
            break
        rows = await session.scalars(select(Project).where(Project.id.in_(missing)))
        ancestors.update({item.id: item for item in rows})
        missing = {item.parent_id for item in rows if item.parent_id is not None}

    def root_id(project: Project) -> int:
        current = project
        for _ in range(4):
            if current.parent_id is None:
                break
            parent = ancestors.get(current.parent_id)
            if parent is None:
                break
            current = parent
        return current.id

    member_keys = {root_id(project) for project in projects}
    members: dict[int, list[int]] = defaultdict(list)
    rows = await session.execute(
        select(ProjectMember.project_id, ProjectMember.user_id)
        .where(ProjectMember.project_id.in_(member_keys))
        .order_by(ProjectMember.user_id)
    )
    for project_id, user_id in rows:
        members[project_id].append(user_id)
    return [_project_out(project, members[root_id(project)]) for project in projects]


async def project_out(session: AsyncSession, project: Project) -> ProjectOut:
    return (await projects_out(session, [project]))[0]


def user_out(user: User, viewer: User) -> UserOut:
    """Email видят только руководитель/администратор и сам пользователь."""
    show_email = viewer.id == user.id or viewer.role in COMPANY_MANAGERS
    return UserOut(
        id=user.id,
        full_name=user.full_name,
        role=user.role,
        has_avatar=user.has_avatar,
        email=user.email if show_email else None,
        is_active=user.is_active,
        manager_id=user.manager_id,
    )


def me_out(user: User) -> MeOut:
    organization = None
    if user.organization is not None:
        organization = OrganizationOut(
            id=user.organization.id,
            name=user.organization.name,
            primary_color=user.organization.primary_color,
            background_color=user.organization.background_color,
            surface_color=user.organization.surface_color,
            text_color=user.organization.text_color,
        )
    return MeOut(
        show_cat_mascot=(
            user.role != UserRole.PERSONAL
            and organization is not None
            and organization.id == get_settings().students_life_mascot_org_id
        ),
        id=user.id,
        full_name=user.full_name,
        role=user.role,
        has_avatar=user.has_avatar,
        email=user.email,
        is_active=user.is_active,
        timezone=user.timezone or "UTC",
        reminder_time=user.reminder_time,
        reminder_enabled=user.reminder_enabled,
        workday_minutes=user.workday_minutes,
        chat_muted=user.chat_muted,
        last_seen_at=user.last_seen_at,
        manager_id=user.manager_id,
        is_superadmin=bool(user.is_superadmin) or user.role == UserRole.SUPERADMIN,
        organization=organization,
    )


def message_out(message: ProjectMessage) -> MessageOut:
    return MessageOut(
        id=message.id,
        project_id=message.project_id,
        body=message.body,
        author=UserBrief.model_validate(message.author),
        created_at=message.created_at,
    )
