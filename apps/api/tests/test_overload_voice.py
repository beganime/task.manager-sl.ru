from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.enums import TaskPriority
from app.services.voice_parser import parse_voice_task
from tests.helpers import corporate_project, leader, olesya, user_id


def test_voice_parser_extracts_russian_fields() -> None:
    parsed = parse_voice_task(
        "Создай задачу: подготовить отчет по проекту Х к пятнице, "
        "приоритет высокий #Отчет #Проект",
        date(2026, 11, 3),
    )
    assert parsed.title == "подготовить отчет по проекту Х"
    assert parsed.due_date == date(2026, 11, 6)
    assert parsed.priority == TaskPriority.HIGH
    assert parsed.tags == ["отчет", "проект"]
    assert parsed.warnings == []


def test_voice_parse_returns_draft_without_creating_task(client: TestClient) -> None:
    headers = olesya(client)
    project = corporate_project(client, headers)
    before = client.get("/tasks?view=all", headers=headers).json()

    response = client.post(
        "/tasks/voice-parse",
        headers=headers,
        json={
            "project_id": project["id"],
            "text": "Создай задачу купить билеты завтра, приоритет критический #поездка",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["title"] == "купить билеты"
    assert response.json()["priority"] == "critical"
    assert response.json()["tags"] == ["поездка"]
    assert client.get("/tasks?view=all", headers=headers).json() == before


def test_task_creation_normalizes_tags(client: TestClient) -> None:
    headers = leader(client)
    project = corporate_project(client, headers)
    me = user_id(client, olesya(client))
    response = client.post(
        "/tasks",
        headers=headers,
        json={
            "project_id": project["id"],
            "primary_assignee_id": me,
            "title": "Задача с тегами",
            "tags": ["#Отчет", "отчет", "Проект-X"],
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["tags"] == ["отчет", "проект-x"]


def test_overload_report_notifies_direct_manager(client: TestClient) -> None:
    leader_headers = leader(client)
    employee_headers = olesya(client)
    project = corporate_project(client, leader_headers)
    employee_id = user_id(client, employee_headers)
    leader_id = user_id(client, leader_headers)

    assigned = client.patch(
        f"/team/{employee_id}/manager",
        headers=leader_headers,
        json={"manager_id": leader_id},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["manager_id"] == leader_id

    due_today = datetime.now(ZoneInfo("Europe/Moscow")).replace(
        hour=18, minute=0, second=0, microsecond=0
    ).isoformat()
    created = client.post(
        "/tasks",
        headers=leader_headers,
        json={
            "project_id": project["id"],
            "primary_assignee_id": employee_id,
            "title": "Перенести тестовый отчет",
            "due_at": due_today,
            "estimate_minutes": 600,
            "priority": "high",
        },
    )
    assert created.status_code == 201, created.text

    report = client.post(
        "/tasks/overload-report",
        headers=employee_headers,
        json={"task_ids": [created.json()["id"]]},
    )
    assert report.status_code == 201, report.text
    body = report.json()
    assert body["manager"]["id"] == leader_id
    assert body["workload_percent"] > 100
    assert body["tasks"][0]["id"] == created.json()["id"]

    notifications = client.get("/notifications", headers=leader_headers).json()
    overload = next(item for item in notifications if item["kind"] == "overload")
    assert "Олеся" in overload["body"]
    assert "Перенести тестовый отчет" in overload["body"]


def test_overload_requires_manager_and_one_or_two_tasks(client: TestClient) -> None:
    leader_headers = leader(client)
    employee_headers = olesya(client)
    employee_id = user_id(client, employee_headers)

    cleared = client.patch(
        f"/team/{employee_id}/manager",
        headers=leader_headers,
        json={"manager_id": None},
    )
    assert cleared.status_code == 200, cleared.text
    missing = client.post(
        "/tasks/overload-report",
        headers=employee_headers,
        json={"task_ids": [1]},
    )
    assert missing.status_code == 422

    empty = client.post(
        "/tasks/overload-report",
        headers=employee_headers,
        json={"task_ids": []},
    )
    assert empty.status_code == 422
