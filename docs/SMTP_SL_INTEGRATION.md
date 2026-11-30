# Интеграция SMTP_SL → Elite Task: создание задач из писем

Инструкция для AI-агента сервиса почтовых ящиков (SMTP_SL). Задача агента:
отслеживать важные письма и создавать из них задачи в Elite Task, раскладывая
по дереву проектов «Почта → подпроект (направление/вуз, например КФУ)».

## 1. Базовые параметры

- **Base URL:** `https://task.manager-sl.ru`
- **Формат:** JSON, `Content-Type: application/json`
- **Авторизация:** `Authorization: Bearer <access_token>` во всех запросах, кроме логина.
- Все даты — ISO 8601 с таймзоной (`2026-11-12T18:00:00+03:00`).

## 2. Сервисный аккаунт

Для интеграции используется отдельный пользователь Elite Task, например
`smtp-sl@elite-task.ru` (создаётся администратором вручную). Агент НЕ должен
использовать личный аккаунт сотрудника.

Администратор заранее:
1. Создаёт пользователя `smtp-sl@elite-task.ru` (роль — обычный менеджер достаточна).
2. Создаёт корневой проект **«Почта»** (корпоративный).
3. Добавляет в него сервисный аккаунт и сотрудников, которые будут получать задачи.

Дальше агент работает сам: создаёт подпроекты внутри «Почты» и задачи в них.

## 3. Авторизация

```http
POST /auth/login
{
  "email": "smtp-sl@elite-task.ru",
  "password": "<пароль сервисного аккаунта>"
}
```

Ответ:

```json
{
  "access_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "user": { "id": 42, "email": "smtp-sl@elite-task.ru", "role": "manager", ... }
}
```

Токен живёт 24 часа (`JWT_EXPIRE_MINUTES=1440`). Правило: **кэшируй токен,
при ответе 401 — перелогинься один раз и повтори запрос**. Не логинься на
каждый запрос: на логине стоит анти-брутфорс (5 попыток / 15 минут).

## 4. Дерево проектов «Почта»

Структура (глубина максимум 2 уровня — это ограничение API):

```
Почта                      ← корневой проект (создаёт админ)
├── КФУ                    ← подпроект (агент создаёт при первом письме)
├── МФТИ
├── Партнёры
└── …
```

### 4.1. Найти корневой проект

```http
GET /projects
Authorization: Bearer <token>
```

Ответ — массив проектов, доступных сервисному аккаунту. Ищи объект с
`"name": "Почта"` и `"parent_id": null`. Запомни его `id` (например, 7).

Если проекта нет — значит админ ещё не создал его или не добавил аккаунт в
участники: зафиксируй ошибку и сообщи человеку, НЕ создавай корневой проект
сам (прав может не хватить, и структура поедет).

### 4.2. Найти или создать подпроект

В том же ответе `GET /projects` ищи проект с `parent_id` = id «Почты» и
нужным именем (например, «КФУ»). Сопоставление ящика/направления с именем
подпроекта — в конфиге агента (см. §6).

Если подпроекта нет — создай:

```http
POST /projects
Authorization: Bearer <token>
{
  "name": "КФУ",
  "description": "Задачи из писем ящика kfu@example.ru",
  "parent_id": 7,
  "member_ids": [],
  "is_personal": false
}
```

Ответ `201` → объект проекта, бери `id`. Участников подпроекту задавать не
нужно — доступ наследуется от корневого проекта.

Кэшируй соответствие «ящик → project_id» локально, чтобы не дёргать
`GET /projects` на каждое письмо. Обновляй кэш при 404/422 от API.

## 5. Создание задачи из письма

```http
POST /tasks
Authorization: Bearer <token>
{
  "project_id": 12,
  "title": "Письмо: Договор на общежитие — требуется ответ",
  "description": "От: rektorat@kfu.ru\nДата: 2026-11-12 09:41\nЯщик: kfu@example.ru\nMessage-ID: <abc123@mail.kfu.ru>\n\nТема: Договор на общежитие\n\nКраткое содержание:\n…",
  "primary_assignee_id": 5,
  "priority": "high",
  "due_at": "2026-11-13T18:00:00+03:00",
  "tags": ["email", "kfu", "msgid-abc123"]
}
```

Поля:

| Поле | Обязательное | Комментарий |
|---|---|---|
| `project_id` | да | id подпроекта (КФУ и т.п.), НЕ корневого — так отчётность чище |
| `title` | да | 2–240 символов. Формат: `Письмо: <тема>` |
| `description` | нет | до 20000 символов. Отправитель, дата, ящик, Message-ID, краткая выжимка письма |
| `primary_assignee_id` | да | id ответственного (см. §6). Должен быть участником проекта, иначе 422 |
| `collaborator_ids` | нет | до 50 наблюдателей |
| `priority` | нет | `low` / `medium` (по умолчанию) / `high` / `critical` |
| `due_at` | нет | дедлайн; ставь только если он реально следует из письма |
| `tags` | нет | до 10 тегов; ОБЯЗАТЕЛЬНО включай `msgid-<id письма>` — это защита от дублей |
| `status` | нет | не передавай, задача создастся как `new` |

Ответ `201` → объект задачи с `id`. Сохрани связку `Message-ID → task_id`
у себя.

Назначенный сотрудник автоматически получит уведомление в приложении
(и в Telegram, если подключил) — слать отдельные уведомления не нужно.

## 6. Маппинг: ящики → подпроекты и ответственные

Держи в конфиге агента таблицу, например:

```yaml
mailboxes:
  kfu@example.ru:
    subproject: "КФУ"
    assignee_email: "ivanov@elite-task.ru"
    priority: high
  partners@example.ru:
    subproject: "Партнёры"
    assignee_email: "petrova@elite-task.ru"
    priority: medium
default:
  subproject: "Входящие"      # подпроект для писем без маппинга
  assignee_email: "admin@elite-task.ru"
  priority: medium
```

Список сотрудников и их id:

```http
GET /users
Authorization: Bearer <token>
```

Сопоставь `assignee_email` → `user.id`, закэшируй. Если ответственный не
найден или не участник проекта (422 «не состоит в проекте») — создай задачу
на `default.assignee_email` и запиши предупреждение в лог.

## 7. Что считать «важным» письмом

Решение принимает SMTP_SL на своей стороне. Рекомендуемые правила:
- отправитель в белом списке (руководство, ключевые контакты вузов);
- ключевые слова темы: «договор», «срочно», «срок», «оплата», «претензия»;
- письмо помечено важным (header `Importance: high`).

СПАМ и рассылки задачами НЕ создавай — задача = требуется действие человека.

## 8. Идемпотентность и защита от дублей

1. Первичный ключ дедупликации — `Message-ID` письма. Храни у себя таблицу
   `message_id → task_id`. Повторная обработка того же письма не должна
   создавать вторую задачу.
2. Перед созданием можно проверить существующие задачи подпроекта:
   `GET /projects/{project_id}/tasks` и поискать свой тег `msgid-...`
   в `tags` (подстраховка после сбоя локальной базы).
3. Если `POST /tasks` умер по таймауту — перед повтором проверь по тегу,
   создалась ли задача на самом деле.

## 9. Ошибки и ретраи

| Код | Значение | Действие агента |
|---|---|---|
| 401 | токен истёк | один раз перелогиниться и повторить |
| 403 | нет доступа к проекту | сообщить админу, задачу отложить |
| 404 | проект удалён/заархивирован | сбросить кэш проектов, пересоздать подпроект |
| 422 | ошибка валидации (плохой assignee, слишком длинный title и т.п.) | исправить данные; текст ошибки в `detail` |
| 429/5xx | нагрузка/сбой | ретрай с backoff: 5с → 30с → 2мин → 10мин, максимум 4 попытки, дальше — в очередь |

Никогда не ретрай 4xx (кроме 401) без изменения запроса.

## 10. Готовый скелет на Python

```python
import httpx

BASE = "https://task.manager-sl.ru"

class EliteTaskClient:
    def __init__(self, email: str, password: str):
        self.email, self.password = email, password
        self.token: str | None = None
        self.client = httpx.Client(base_url=BASE, timeout=30)

    def _login(self):
        r = self.client.post("/auth/login", json={"email": self.email, "password": self.password})
        r.raise_for_status()
        self.token = r.json()["access_token"]

    def request(self, method: str, path: str, **kwargs):
        if not self.token:
            self._login()
        r = self.client.request(method, path, headers={"Authorization": f"Bearer {self.token}"}, **kwargs)
        if r.status_code == 401:           # токен протух — один релогин
            self._login()
            r = self.client.request(method, path, headers={"Authorization": f"Bearer {self.token}"}, **kwargs)
        r.raise_for_status()
        return r.json()

    def find_or_create_subproject(self, root_name: str, sub_name: str, description: str = "") -> int:
        projects = self.request("GET", "/projects")
        root = next(p for p in projects if p["name"] == root_name and p["parent_id"] is None)
        for p in projects:
            if p["parent_id"] == root["id"] and p["name"] == sub_name:
                return p["id"]
        created = self.request("POST", "/projects", json={
            "name": sub_name, "description": description,
            "parent_id": root["id"], "member_ids": [], "is_personal": False,
        })
        return created["id"]

    def create_task_from_email(self, *, project_id, assignee_id, subject, sender,
                               received_at, message_id, summary, priority, due_at=None):
        title = f"Письмо: {subject}"[:240]
        return self.request("POST", "/tasks", json={
            "project_id": project_id,
            "title": title,
            "description": (
                f"От: {sender}\nДата: {received_at}\nMessage-ID: {message_id}\n\n"
                f"Краткое содержание:\n{summary}"
            ),
            "primary_assignee_id": assignee_id,
            "priority": priority,
            "due_at": due_at,
            "tags": ["email", f"msgid-{message_id}"],
        })
```

## 11. Что НЕ делать

- Не создавай задачи в личных проектах сотрудников — только в дереве «Почта».
- Не создавай вложения и комментарии без необходимости (API есть, но для MVP достаточно текста в `description`).
- Не публикуй служебные сообщения в чат проекта (`/projects/{id}/messages`) — чат для людей.
- Не храни пароль в коде — бери из переменных окружения SMTP_SL.
- Не создавай подпроекты глубже одного уровня — API вернёт 422.
