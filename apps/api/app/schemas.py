import re
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.enums import DateCalcMode, EventScope, NotificationKind, TaskPriority, TaskStatus, UserRole

HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
HH_MM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
TAG_NAME = re.compile(r"^[\w-]{1,48}$", re.UNICODE)


def _reject_nulls(model: BaseModel, fields: tuple[str, ...]) -> None:
    """PATCH-схемы: поле можно не передавать, но нельзя явно передать null."""
    for name in fields:
        if name in model.model_fields_set and getattr(model, name) is None:
            raise ValueError(f"Поле «{name}» не может быть пустым")


def _normalize_tags(values: list[str]) -> list[str]:
    result: list[str] = []
    for raw in values:
        value = raw.strip().lstrip("#").lower()
        if not TAG_NAME.fullmatch(value):
            raise ValueError("Тег должен содержать только буквы, цифры, _ или -")
        if value not in result:
            result.append(value)
    return result


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Пользователи и авторизация
# ---------------------------------------------------------------------------


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    timezone: str | None = Field(default=None, max_length=64)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=160)
    timezone: str | None = Field(default=None, max_length=64)

    @field_validator("full_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Укажите имя")
        return value

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        if value.isdigit() or value.isalpha():
            raise ValueError("Пароль должен содержать буквы и цифры")
        return value


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        if value.isdigit() or value.isalpha():
            raise ValueError("Пароль должен содержать буквы и цифры")
        return value


class UserBrief(ORMModel):
    id: int
    full_name: str
    role: UserRole
    has_avatar: bool = False


class OrganizationOut(ORMModel):
    """Компания пользователя: название и тема оформления в HEX."""

    id: int
    name: str
    primary_color: str = "#F07A2B"
    background_color: str = "#F7F4F0"
    surface_color: str = "#FFFFFF"
    text_color: str = "#231A15"


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    primary_color: str | None = None
    background_color: str | None = None
    surface_color: str | None = None
    text_color: str | None = None

    @field_validator("primary_color", "background_color", "surface_color", "text_color")
    @classmethod
    def valid_color(cls, value: str | None) -> str | None:
        if value is not None and not HEX_COLOR.match(value):
            raise ValueError("Цвет в формате #RRGGBB")
        return value

    @model_validator(mode="after")
    def no_nulls(self) -> "OrganizationUpdate":
        _reject_nulls(self, ("name",))
        return self


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    primary_color: str = "#F07A2B"
    background_color: str = "#F7F4F0"
    surface_color: str = "#FFFFFF"
    text_color: str = "#231A15"

    @field_validator("primary_color", "background_color", "surface_color", "text_color")
    @classmethod
    def valid_color(cls, value: str) -> str:
        if not HEX_COLOR.match(value):
            raise ValueError("Цвет в формате #RRGGBB")
        return value


class UserOut(UserBrief):
    # email раскрывается только руководителю/администратору и самому пользователю.
    email: str | None = None
    is_active: bool
    manager_id: int | None = None


class MeOut(UserOut):
    show_cat_mascot: bool = False
    timezone: str
    reminder_time: str | None
    reminder_enabled: bool
    workday_minutes: int
    chat_muted: bool = False
    last_seen_at: datetime | None = None
    is_superadmin: bool = False
    organization: OrganizationOut | None = None


class MeUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    timezone: str | None = Field(default=None, max_length=64)
    reminder_time: str | None = None
    reminder_enabled: bool | None = None
    workday_minutes: int | None = Field(default=None, ge=60, le=960)
    chat_muted: bool | None = None

    @field_validator("reminder_time")
    @classmethod
    def valid_time(cls, value: str | None) -> str | None:
        if value is not None and not HH_MM.match(value):
            raise ValueError("Время напоминания в формате ЧЧ:ММ")
        return value

    @model_validator(mode="after")
    def no_nulls(self) -> "MeUpdate":
        _reject_nulls(
            self, ("full_name", "timezone", "reminder_enabled", "workday_minutes", "chat_muted")
        )
        return self


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: MeOut


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=40, max_length=4096)


class WsTicketOut(BaseModel):
    ticket: str
    expires_in: int


class ManagerAssignment(BaseModel):
    manager_id: int | None = None


# ---------------------------------------------------------------------------
# Проекты
# ---------------------------------------------------------------------------


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=5000)
    member_ids: list[int] = Field(default_factory=list, max_length=200)
    is_personal: bool = False
    color: str | None = None
    # Подпроект: id родительского проекта (глубина дерева — не более 2 уровней).
    parent_id: int | None = None

    @field_validator("color")
    @classmethod
    def valid_color(cls, value: str | None) -> str | None:
        if value is not None and not HEX_COLOR.match(value):
            raise ValueError("Цвет в формате #RRGGBB")
        return value


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    is_archived: bool | None = None
    color: str | None = None

    @field_validator("color")
    @classmethod
    def valid_color(cls, value: str | None) -> str | None:
        if value is not None and not HEX_COLOR.match(value):
            raise ValueError("Цвет в формате #RRGGBB")
        return value

    @model_validator(mode="after")
    def no_nulls(self) -> "ProjectUpdate":
        _reject_nulls(self, ("name", "description", "is_archived", "color"))
        return self


class ProjectOut(ORMModel):
    id: int
    name: str
    description: str
    owner_id: int
    is_archived: bool
    is_personal: bool = False
    color: str = "#F07A2B"
    parent_id: int | None = None
    member_ids: list[int] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Сообщение не может быть пустым")
        return value.strip()


class MessageOut(ORMModel):
    id: int
    project_id: int
    body: str
    author: UserBrief
    created_at: datetime


class MemberUpdate(BaseModel):
    """Добавить участника по id (корпоративные проекты) или по email (приглашение в личный)."""

    user_id: int | None = None
    email: EmailStr | None = None

    @model_validator(mode="after")
    def one_of(self) -> "MemberUpdate":
        if (self.user_id is None) == (self.email is None):
            raise ValueError("Укажите user_id или email")
        return self


# ---------------------------------------------------------------------------
# Задачи
# ---------------------------------------------------------------------------


class ChecklistCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    position: int = Field(default=0, ge=0)


class ChecklistUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    is_done: bool | None = None
    position: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def no_nulls(self) -> "ChecklistUpdate":
        _reject_nulls(self, ("title", "is_done", "position"))
        return self


class ChecklistOut(ORMModel):
    id: int
    title: str
    is_done: bool
    position: int


class TaskCreate(BaseModel):
    project_id: int
    title: str = Field(min_length=2, max_length=240)
    description: str = Field(default="", max_length=20_000)
    primary_assignee_id: int
    collaborator_ids: list[int] = Field(default_factory=list, max_length=50)
    parent_task_id: int | None = None
    due_at: datetime | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    status: TaskStatus = TaskStatus.NEW
    waiting_reason: str | None = Field(default=None, max_length=2000)
    estimate_minutes: int | None = Field(default=None, ge=5, le=24 * 60)
    tags: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Название слишком короткое")
        return value

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: list[str]) -> list[str]:
        return _normalize_tags(value)

    @model_validator(mode="after")
    def validate_waiting_reason(self) -> "TaskCreate":
        if self.status == TaskStatus.WAITING and not (self.waiting_reason or "").strip():
            raise ValueError("Для статуса ожидания укажите причину")
        return self


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=240)
    description: str | None = Field(default=None, max_length=20_000)
    primary_assignee_id: int | None = None
    collaborator_ids: list[int] | None = Field(default=None, max_length=50)
    parent_task_id: int | None = None
    due_at: datetime | None = None
    priority: TaskPriority | None = None
    status: TaskStatus | None = None
    waiting_reason: str | None = Field(default=None, max_length=2000)
    overdue_reason: str | None = Field(default=None, min_length=3, max_length=2000)
    estimate_minutes: int | None = Field(default=None, ge=5, le=24 * 60)
    # Персональное избранное текущего пользователя (не меняет задачу для других).
    is_favorite: bool | None = None
    tags: list[str] | None = Field(default=None, max_length=10)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _normalize_tags(value)

    @model_validator(mode="after")
    def no_nulls(self) -> "TaskUpdate":
        # Раньше {"title": null} доходил до БД и падал IntegrityError (500).
        _reject_nulls(
            self,
            (
                "title",
                "description",
                "primary_assignee_id",
                "collaborator_ids",
                "priority",
                "status",
                "is_favorite",
                "tags",
            ),
        )
        if self.title is not None:
            self.title = self.title.strip()
            if len(self.title) < 2:
                raise ValueError("Название слишком короткое")
        return self


class TaskListItem(ORMModel):
    folder_id: int | None = None
    created_at: datetime
    id: int
    project_id: int
    project_name: str
    title: str
    status: TaskStatus
    priority: TaskPriority
    due_at: datetime | None
    primary_assignee: UserBrief
    is_favorite: bool
    is_hidden: bool = False
    estimate_minutes: int | None = None
    completed_at: datetime | None = None
    updated_at: datetime
    tags: list[str] = Field(default_factory=list)


class AuthorEntry(ORMModel):
    id: int
    body: str
    author: UserBrief
    created_at: datetime


class ActivityOut(ORMModel):
    id: int
    action: str
    details: dict
    actor: UserBrief
    created_at: datetime


class AttachmentOut(ORMModel):
    id: int
    original_name: str
    content_type: str
    size: int
    created_at: datetime


class TaskProgressItem(BaseModel):
    user_id: int
    full_name: str
    count: int = Field(ge=0)


class TaskOut(ORMModel):
    can_close: bool = False
    id: int
    project_id: int
    project_name: str
    parent_task_id: int | None
    creator: UserBrief
    primary_assignee: UserBrief
    collaborators: list[UserBrief]
    title: str
    description: str
    status: TaskStatus
    priority: TaskPriority
    due_at: datetime | None
    waiting_reason: str | None
    overdue_reason: str | None
    overdue_reason_updated_at: datetime | None
    is_favorite: bool
    is_hidden: bool = False
    estimate_minutes: int | None = None
    completed_at: datetime | None = None
    checklist: list[ChecklistOut]
    notes: list[AuthorEntry]
    comments: list[AuthorEntry]
    activities: list[ActivityOut]
    attachments: list[AttachmentOut]
    created_at: datetime
    updated_at: datetime
    tags: list[str] = Field(default_factory=list)
    my_progress_count: int = 0
    progress_by_employee: list[TaskProgressItem] = Field(default_factory=list)


class OverloadReportCreate(BaseModel):
    task_ids: list[int] = Field(min_length=1, max_length=2)

    @field_validator("task_ids")
    @classmethod
    def unique_tasks(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("Задачи не должны повторяться")
        return value


class OverloadReportOut(BaseModel):
    id: int
    manager: UserBrief
    workload_percent: int
    planned_minutes: int
    capacity_minutes: int
    tasks: list[TaskListItem]
    created_at: datetime


class VoiceTaskParseRequest(BaseModel):
    text: str = Field(min_length=2, max_length=2000)
    project_id: int

    @field_validator("text")
    @classmethod
    def non_blank_text(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Распознанный текст слишком короткий")
        return value


class VoiceTaskDraft(BaseModel):
    source_text: str
    title: str
    due_date: date | None
    priority: TaskPriority
    tags: list[str]
    warnings: list[str]


class TextCreate(BaseModel):
    body: str = Field(min_length=1, max_length=10_000)

    @field_validator("body")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Текст не может быть пустым")
        return value.strip()


# ---------------------------------------------------------------------------
# Уведомления, дашборд, команда, поиск
# ---------------------------------------------------------------------------


class NotificationOut(ORMModel):
    id: int
    task_id: int | None
    project_id: int | None = None
    kind: NotificationKind
    title: str
    body: str
    is_read: bool
    created_at: datetime


class PushTokenCreate(BaseModel):
    token: str = Field(
        min_length=20,
        max_length=255,
        pattern=r"^(Exponent|Expo)PushToken\[[^\]]+\]$",
    )
    platform: str = Field(pattern=r"^(ios|android)$")
    device_name: str | None = Field(default=None, max_length=120)


class PushTokenOut(ORMModel):
    id: int
    platform: str
    device_name: str | None
    created_at: datetime
    last_seen_at: datetime


class WorkloadOut(BaseModel):
    """Нагрузка дня: время ритуала вычитается из рабочего дня."""

    workday_minutes: int
    ritual_minutes: int
    free_minutes: int
    planned_minutes: int
    deadlines_today: int
    overloaded: bool
    percent: int
    message: str | None


class DashboardOut(BaseModel):
    today: int
    overdue: int
    waiting: int
    done_this_week: int
    priorities: list[TaskListItem]
    local_date: date | None = None
    timezone: str | None = None
    workload: WorkloadOut | None = None


class TeamMemberSummary(BaseModel):
    user: UserBrief
    total: int
    in_progress: int
    overdue: int
    waiting: int


class PresenceEntry(BaseModel):
    """Активность сотрудника: в сети ли сейчас и подключён ли Telegram."""

    user: UserBrief
    last_seen_at: datetime | None
    online: bool
    telegram_connected: bool
    # Открытые задачи сотрудника (не done/cancelled) — для списка команды.
    open_tasks: int = 0


class SearchResponse(BaseModel):
    tasks: list[TaskListItem]
    projects: list[ProjectOut]
    users: list[UserOut]


# ---------------------------------------------------------------------------
# Утренний ритуал
# ---------------------------------------------------------------------------


class RoutineCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    icon: str = Field(default="sun", min_length=1, max_length=40, pattern=r"^[a-z0-9-]+$")
    color: str = "#F07A2B"
    duration_minutes: int = Field(default=5, ge=1, le=240)
    position: int | None = Field(default=None, ge=0)

    @field_validator("color")
    @classmethod
    def valid_color(cls, value: str) -> str:
        if not HEX_COLOR.match(value):
            raise ValueError("Цвет в формате #RRGGBB")
        return value

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Название не может быть пустым")
        return value


class RoutineUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    icon: str | None = Field(default=None, min_length=1, max_length=40, pattern=r"^[a-z0-9-]+$")
    color: str | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=240)
    position: int | None = Field(default=None, ge=0)

    @field_validator("color")
    @classmethod
    def valid_color(cls, value: str | None) -> str | None:
        if value is not None and not HEX_COLOR.match(value):
            raise ValueError("Цвет в формате #RRGGBB")
        return value

    @model_validator(mode="after")
    def no_nulls(self) -> "RoutineUpdate":
        _reject_nulls(self, ("title", "icon", "color", "duration_minutes", "position"))
        return self


class RoutineOut(BaseModel):
    id: int
    title: str
    icon: str
    color: str
    duration_minutes: int
    position: int
    done: bool
    streak: int


class RoutineDay(BaseModel):
    day: date
    done: int
    total: int


class RitualOut(BaseModel):
    day: date
    timezone: str
    routines: list[RoutineOut]
    total_minutes: int
    done_minutes: int
    streak: int
    best_streak: int
    week: list[RoutineDay]
    reminder_time: str | None
    reminder_enabled: bool


class CheckinRequest(BaseModel):
    day: date | None = None


# ---------------------------------------------------------------------------
# Календарь
# ---------------------------------------------------------------------------


class DateCalcRequest(BaseModel):
    start_date: date | None = None
    days: int = Field(ge=-3650, le=3650)
    mode: DateCalcMode = DateCalcMode.CALENDAR


class DateCalcOut(BaseModel):
    start_date: date
    result_date: date
    days: int
    mode: DateCalcMode
    weekday: int
    calendar_days: int
    business_days: int
    timezone: str


class EventCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    starts_at: datetime
    ends_at: datetime | None = None
    all_day: bool = True
    project_id: int | None = None
    scope: EventScope = EventScope.PERSONAL
    task_id: int | None = None
    color: str | None = None

    @field_validator("color")
    @classmethod
    def valid_color(cls, value: str | None) -> str | None:
        if value is not None and not HEX_COLOR.match(value):
            raise ValueError("Цвет в формате #RRGGBB")
        return value

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Название не может быть пустым")
        return value

    @model_validator(mode="after")
    def valid_range(self) -> "EventCreate":
        if self.project_id is not None and "scope" not in self.model_fields_set:
            self.scope = EventScope.PROJECT
        if self.scope == EventScope.PROJECT and self.project_id is None:
            raise ValueError("Для события проекта выберите проект")
        if self.scope != EventScope.PROJECT and self.project_id is not None:
            raise ValueError("Проект допустим только для проектного события")
        if self.starts_at.tzinfo is None:
            raise ValueError("Укажите дату с часовым поясом (ISO 8601 с Z или смещением)")
        if self.ends_at is not None:
            if self.ends_at.tzinfo is None:
                raise ValueError("Укажите дату окончания с часовым поясом")
            if self.ends_at < self.starts_at:
                raise ValueError("Окончание раньше начала")
        return self


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    all_day: bool | None = None
    color: str | None = None

    @field_validator("color")
    @classmethod
    def valid_color(cls, value: str | None) -> str | None:
        if value is not None and not HEX_COLOR.match(value):
            raise ValueError("Цвет в формате #RRGGBB")
        return value

    @model_validator(mode="after")
    def no_nulls(self) -> "EventUpdate":
        _reject_nulls(self, ("title", "description", "starts_at", "all_day", "color"))
        for value in (self.starts_at, self.ends_at):
            if value is not None and value.tzinfo is None:
                raise ValueError("Укажите дату с часовым поясом")
        return self


class EventOut(BaseModel):
    id: int
    owner_id: int
    project_id: int | None
    project_name: str | None
    task_id: int | None
    scope: EventScope
    title: str
    description: str
    starts_at: datetime
    ends_at: datetime | None
    all_day: bool
    color: str
    can_edit: bool
    created_at: datetime


class CalendarItem(BaseModel):
    kind: str  # "event" | "task"
    id: int
    title: str
    day: date
    starts_at: datetime
    ends_at: datetime | None
    all_day: bool
    color: str
    project_id: int | None
    project_name: str | None
    task_id: int | None
    scope: EventScope | None = None
    status: TaskStatus | None = None
    priority: TaskPriority | None = None


class CalendarOut(BaseModel):
    from_date: date
    to_date: date
    timezone: str
    items: list[CalendarItem]


# ---------------------------------------------------------------------------
# Административная панель
# ---------------------------------------------------------------------------


class AdminUserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=160)
    role: UserRole = UserRole.MANAGER
    manager_id: int | None = None
    workday_minutes: int = Field(default=480, ge=60, le=960)
    # Только суперадмин платформы может указать компанию явно (онбординг клиента).
    organization_id: int | None = None

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Имя слишком короткое")
        return value

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        if value.isdigit() or value.isalpha():
            raise ValueError("Пароль должен содержать буквы и цифры")
        return value


class AdminUserUpdate(BaseModel):
    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    role: UserRole | None = None
    is_active: bool | None = None
    manager_id: int | None = None
    workday_minutes: int | None = Field(default=None, ge=60, le=960)

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Имя слишком короткое")
        return value

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: str | None) -> str | None:
        if value is not None and (value.isdigit() or value.isalpha()):
            raise ValueError("Пароль должен содержать буквы и цифры")
        return value


class AdminUserOut(BaseModel):
    organization_id: int | None = None
    id: int
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    manager_id: int | None
    workday_minutes: int
    created_at: datetime
    total_tasks: int = 0
    open_tasks: int = 0
    overdue_tasks: int = 0


class AdminProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=5000)
    owner_id: int
    member_ids: list[int] = Field(default_factory=list, max_length=200)
    color: str = "#2F7D5B"

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Название слишком короткое")
        return value

    @field_validator("color")
    @classmethod
    def valid_color(cls, value: str) -> str:
        if not HEX_COLOR.match(value):
            raise ValueError("Цвет в формате #RRGGBB")
        return value


class AdminProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    owner_id: int | None = None
    member_ids: list[int] | None = Field(default=None, max_length=200)
    color: str | None = None
    is_archived: bool | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Название слишком короткое")
        return value

    @field_validator("color")
    @classmethod
    def valid_color(cls, value: str | None) -> str | None:
        if value is not None and not HEX_COLOR.match(value):
            raise ValueError("Цвет в формате #RRGGBB")
        return value


class AdminProjectOut(BaseModel):
    id: int
    name: str
    description: str
    owner_id: int
    owner_name: str
    member_ids: list[int]
    is_archived: bool
    color: str
    total_tasks: int
    open_tasks: int
    overdue_tasks: int
    completion_percent: int
    created_at: datetime
    updated_at: datetime


class AdminTaskOut(BaseModel):
    id: int
    project_id: int
    project_name: str
    title: str
    description: str
    creator: UserBrief
    primary_assignee: UserBrief
    status: TaskStatus
    priority: TaskPriority
    due_at: datetime | None
    waiting_reason: str | None
    estimate_minutes: int | None
    tags: list[str]
    created_at: datetime
    updated_at: datetime


class AdminKpis(BaseModel):
    users_total: int
    active_employees: int
    projects_active: int
    tasks_open: int
    tasks_overdue: int
    tasks_done_30d: int
    completion_percent: int
    overload_reports_30d: int


class AdminDistributionItem(BaseModel):
    key: str
    label: str
    count: int


class AdminEmployeeAnalytics(BaseModel):
    user: UserBrief
    manager_name: str | None
    open_tasks: int
    overdue_tasks: int
    done_30d: int
    planned_minutes: int
    capacity_minutes: int
    workload_percent: int


class AdminProjectAnalytics(BaseModel):
    id: int
    name: str
    color: str
    total_tasks: int
    open_tasks: int
    overdue_tasks: int
    completion_percent: int


class AdminOverloadAnalytics(BaseModel):
    id: int
    employee_name: str
    manager_name: str
    workload_percent: int
    task_titles: list[str]
    created_at: datetime


class AdminRecentTask(BaseModel):
    id: int
    title: str
    project_name: str
    creator_name: str
    assignee_name: str
    status: TaskStatus
    created_at: datetime
    total_progress: int
    progress_by_employee: list[TaskProgressItem] = Field(default_factory=list)


class AdminAnalyticsOut(BaseModel):
    generated_at: datetime
    kpis: AdminKpis
    statuses: list[AdminDistributionItem]
    priorities: list[AdminDistributionItem]
    employees: list[AdminEmployeeAnalytics]
    projects: list[AdminProjectAnalytics]
    recent_overloads: list[AdminOverloadAnalytics]
    recent_tasks: list[AdminRecentTask]


class IntegrationKeyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class IntegrationKeyOut(BaseModel):
    id: int
    name: str
    key_prefix: str
    is_active: bool
    created_at: datetime
    last_used_at: datetime | None


class IntegrationKeyCreated(IntegrationKeyOut):
    api_key: str


class CrmLeadIn(BaseModel):
    external_id: str = Field(min_length=1, max_length=80)
    full_name: str = Field(min_length=1, max_length=255)
    phone: str = Field(default="", max_length=80)
    email: str = Field(default="", max_length=255)
    direction: str = Field(default="", max_length=100)
    crm_url: str = Field(default="", max_length=1000)
    occurred_at: datetime


class CrmWeeklyReportIn(BaseModel):
    period_label: str = Field(min_length=1, max_length=120)
    total: int = Field(ge=0)
    claimed: int = Field(ge=0)
    processed: int = Field(ge=0)
    unprocessed: int = Field(ge=0)
    average_claim_minutes: int | None = Field(default=None, ge=0)
    managers: list[str] = Field(default_factory=list, max_length=100)


class TelegramLinkOut(BaseModel):
    bot_username: str
    deep_link: str
    expires_at: datetime


class TelegramStatusOut(BaseModel):
    connected: bool
    username: str | None = None


class TesterApplicationCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    country: str = Field(min_length=2, max_length=100)
    city: str = Field(min_length=2, max_length=120)
    comment: str = Field(default="", max_length=2000)
    locale: str = Field(default="ru", pattern=r"^(ru|en)$")
    website: str = Field(default="", max_length=200)

    @field_validator("full_name", "country", "city", "comment")
    @classmethod
    def clean_tester_text(cls, value: str) -> str:
        return value.strip()


class TesterApplicationUpdate(BaseModel):
    status: str = Field(pattern=r"^(new|contacted|accepted|rejected)$")


class TesterApplicationOut(ORMModel):
    id: int
    full_name: str
    email: EmailStr
    country: str
    city: str
    comment: str
    locale: str
    status: str
    created_at: datetime
    updated_at: datetime


class BulkTaskCreate(BaseModel):
    """Массовое создание: одна и та же задача каждому выбранному исполнителю."""

    project_id: int
    title: str = Field(min_length=2, max_length=240)
    description: str = Field(default="", max_length=20_000)
    assignee_ids: list[int] = Field(min_length=1, max_length=100)
    due_at: datetime | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    estimate_minutes: int | None = Field(default=None, ge=5, le=24 * 60)
    tags: list[str] = Field(default_factory=list, max_length=10)


class RecurringTemplateCreate(BaseModel):
    """Шаблон повторяющейся задачи (ежедневно или еженедельно)."""

    project_id: int
    title: str = Field(min_length=2, max_length=240)
    description: str = Field(default="", max_length=20_000)
    assignee_ids: list[int] = Field(min_length=1, max_length=100)
    priority: TaskPriority = TaskPriority.MEDIUM
    estimate_minutes: int | None = Field(default=None, ge=5, le=24 * 60)
    tags: list[str] = Field(default_factory=list, max_length=10)
    interval: str = Field(pattern=r"^(daily|weekly)$")
    next_run_at: datetime | None = None


class RecurringTemplateOut(ORMModel):
    id: int
    project_id: int
    creator_id: int
    title: str
    description: str
    priority: TaskPriority
    assignee_ids: list[int]
    estimate_minutes: int | None
    tags: list[str]
    interval: str
    next_run_at: datetime
    is_active: bool
    created_at: datetime


class DeliveryOut(BaseModel):
    """Строка журнала доставки уведомлений."""

    id: int
    user_id: int
    user_name: str
    channel: str
    status: str
    detail: str
    title: str
    created_at: datetime


class TeamTelegramStatusOut(BaseModel):
    """Кто из команды подключил Telegram-бота для уведомлений."""

    user: UserBrief
    telegram_connected: bool
