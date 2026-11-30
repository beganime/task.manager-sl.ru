import re
from dataclasses import dataclass
from datetime import date, timedelta

from app.enums import TaskPriority

HASHTAG = re.compile(r"(?<!\w)#([\w-]{1,48})", re.UNICODE)
COMMAND_PREFIX = re.compile(
    r"^\s*(?:пожалуйста[, ]+)?(?:создай|создать|добавь|добавить)\s+задач[ау]\s*[:,-]?\s*",
    re.IGNORECASE,
)
PRIORITY = re.compile(
    r"(?:,?\s*(?:приоритет|с\s+приоритетом)\s*[:=-]?\s*"
    r"(низкий|низкая|средний|средняя|высокий|высокая|критический|критическая))"
    r"|(?:(низкий|средний|высокий|критический)\s+приоритет)",
    re.IGNORECASE,
)
RELATIVE_DAY = re.compile(r"\b(сегодня|завтра|послезавтра)\b", re.IGNORECASE)
ABSOLUTE_DATE = re.compile(
    r"\b(?:к|до)?\s*(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\b",
    re.IGNORECASE,
)
WEEKDAY = re.compile(
    r"\b(?:к|до)\s+(понедельник(?:у|а)?|вторник(?:у|а)?|сред[еу]|четверг(?:у|а)?|"
    r"пятниц[еу]|суббот[еу]|воскресень[юя])\b",
    re.IGNORECASE,
)

PRIORITY_MAP = {
    "низкий": TaskPriority.LOW,
    "низкая": TaskPriority.LOW,
    "средний": TaskPriority.MEDIUM,
    "средняя": TaskPriority.MEDIUM,
    "высокий": TaskPriority.HIGH,
    "высокая": TaskPriority.HIGH,
    "критический": TaskPriority.CRITICAL,
    "критическая": TaskPriority.CRITICAL,
}
WEEKDAY_PREFIXES = {
    "понедельник": 0,
    "вторник": 1,
    "сред": 2,
    "четверг": 3,
    "пятниц": 4,
    "суббот": 5,
    "воскресень": 6,
}


@dataclass(frozen=True)
class ParsedVoiceTask:
    source_text: str
    title: str
    due_date: date | None
    priority: TaskPriority
    tags: list[str]
    warnings: list[str]


def _priority(match: re.Match[str] | None) -> TaskPriority:
    if match is None:
        return TaskPriority.MEDIUM
    value = (match.group(1) or match.group(2) or "").lower()
    return PRIORITY_MAP.get(value, TaskPriority.MEDIUM)


def _weekday_index(value: str) -> int:
    lowered = value.lower()
    for prefix, index in WEEKDAY_PREFIXES.items():
        if lowered.startswith(prefix):
            return index
    raise ValueError("Неизвестный день недели")


def _parse_due_date(text: str, today: date) -> tuple[date | None, re.Match[str] | None, str | None]:
    relative = RELATIVE_DAY.search(text)
    if relative:
        offsets = {"сегодня": 0, "завтра": 1, "послезавтра": 2}
        return today + timedelta(days=offsets[relative.group(1).lower()]), relative, None

    weekday = WEEKDAY.search(text)
    if weekday:
        target = _weekday_index(weekday.group(1))
        delta = (target - today.weekday()) % 7
        if delta == 0:
            delta = 7
        return today + timedelta(days=delta), weekday, None

    absolute = ABSOLUTE_DATE.search(text)
    if absolute:
        day_value = int(absolute.group(1))
        month_value = int(absolute.group(2))
        raw_year = absolute.group(3)
        year_value = today.year if raw_year is None else int(raw_year)
        if year_value < 100:
            year_value += 2000
        try:
            result = date(year_value, month_value, day_value)
        except ValueError:
            return None, absolute, "Не удалось распознать дату"
        if raw_year is None and result < today:
            result = date(today.year + 1, month_value, day_value)
        return result, absolute, None

    return None, None, "Срок не распознан — выберите дату вручную"


def parse_voice_task(text: str, today: date) -> ParsedVoiceTask:
    source = " ".join(text.strip().split())
    tags: list[str] = []
    for value in HASHTAG.findall(source):
        normalized = value.lower()
        if normalized not in tags:
            tags.append(normalized)

    priority_match = PRIORITY.search(source)
    due_date, due_match, due_warning = _parse_due_date(source, today)

    title = COMMAND_PREFIX.sub("", source)
    title = HASHTAG.sub("", title)
    title = PRIORITY.sub("", title)
    if due_match is not None:
        start, end = due_match.span()
        # The match was found in source; remove the same phrase case-insensitively from title.
        phrase = source[start:end].strip()
        if phrase:
            title = re.sub(re.escape(phrase), "", title, count=1, flags=re.IGNORECASE)
    title = re.sub(r"\s+", " ", title).strip(" ,.;:-")
    if len(title) < 2:
        raise ValueError("Не удалось выделить название задачи")

    warnings = [due_warning] if due_warning else []
    return ParsedVoiceTask(
        source_text=source,
        title=title[:240],
        due_date=due_date,
        priority=_priority(priority_match),
        tags=tags[:10],
        warnings=warnings,
    )
