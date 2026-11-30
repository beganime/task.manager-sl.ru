from enum import StrEnum


class UserRole(StrEnum):
    # Суперадминистратор платформы: управляет компаниями, видит всё.
    # Назначается только другим суперадминистратором.
    SUPERADMIN = "superadmin"
    LEADER = "leader"
    ADMIN = "admin"
    CHIEF_MANAGER = "chief_manager"
    MANAGER = "manager"
    # Личный аккаунт: человек вне компании, работает только со своими
    # личными проектами и проектами, куда его пригласили.
    PERSONAL = "personal"


CORPORATE_ROLES = (
    UserRole.SUPERADMIN,
    UserRole.LEADER,
    UserRole.ADMIN,
    UserRole.CHIEF_MANAGER,
    UserRole.MANAGER,
)
COMPANY_MANAGERS = (UserRole.SUPERADMIN, UserRole.LEADER, UserRole.ADMIN, UserRole.CHIEF_MANAGER)


class TaskStatus(StrEnum):
    NEW = "new"
    IN_PROGRESS = "in_progress"
    WAITING = "waiting"
    REVIEW = "review"
    DONE = "done"
    CANCELLED = "cancelled"


class TaskPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class NotificationKind(StrEnum):
    ASSIGNED = "assigned"
    COMMENT = "comment"
    DEADLINE = "deadline"
    STATUS = "status"
    MENTION = "mention"
    EVENT = "event"
    OVERLOAD = "overload"
    OVERDUE = "overdue"
    # Сообщение в чате проекта (task_id пустой, ссылка в project_id).
    CHAT = "chat"


class EventScope(StrEnum):
    PERSONAL = "personal"
    PROJECT = "project"
    COMPANY = "company"


class DateCalcMode(StrEnum):
    CALENDAR = "calendar"
    BUSINESS = "business"
