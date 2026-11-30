from fastapi.testclient import TestClient

from app.config import get_settings
from app.routers import integrations
from tests.conftest import login_headers


def test_integration_key_creates_task_and_can_be_revoked(client: TestClient) -> None:
    headers = login_headers(client, "leader@elite-task.ru")
    created = client.post(
        "/integrations/keys",
        headers=headers,
        json={"name": "CRM bridge"},
    )
    assert created.status_code == 201, created.text
    key = created.json()["api_key"]
    bridge_headers = {"X-API-Key": key}

    projects = client.get("/integrations/v1/projects", headers=bridge_headers)
    users = client.get("/integrations/v1/users", headers=bridge_headers)
    assert projects.status_code == 200
    assert users.status_code == 200
    project = projects.json()[0]
    assignee = next(item for item in users.json() if item["email"] == "olesya@elite-task.ru")

    task = client.post(
        "/integrations/v1/tasks",
        headers=bridge_headers,
        json={
            "project_id": project["id"],
            "title": "Задача из CRM",
            "primary_assignee_id": assignee["id"],
            "priority": "high",
            "tags": ["crm"],
        },
    )
    assert task.status_code == 201, task.text
    assert task.json()["title"] == "Задача из CRM"

    revoked = client.delete(
        f"/integrations/keys/{created.json()['id']}", headers=headers
    )
    assert revoked.status_code == 204
    assert client.get("/integrations/v1/projects", headers=bridge_headers).status_code == 401


def test_telegram_link_is_short_lived_and_user_specific(client: TestClient) -> None:
    headers = login_headers(client, "leader@elite-task.ru")
    link = client.post("/integrations/telegram/link", headers=headers)
    status = client.get("/integrations/telegram/status", headers=headers)
    assert link.status_code == 200
    assert link.json()["deep_link"].startswith(
        "https://t.me/sl_system_notifications_bot?start="
    )
    assert status.status_code == 200
    assert status.json() == {"connected": False, "username": None}


def test_telegram_task_wizard_creates_assignment(client: TestClient, monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "telegram_webhook_secret", "test-secret")
    sent: list[str] = []
    monkeypatch.setattr(integrations, "_send_telegram", lambda chat_id, text, buttons=None: sent.append(text))
    monkeypatch.setattr(integrations, "_telegram_request", lambda method, payload: None)
    headers = login_headers(client, "leader@elite-task.ru")
    link = client.post("/integrations/telegram/link", headers=headers).json()["deep_link"]
    code = link.split("start=", 1)[1]
    webhook = "/integrations/telegram/webhook/test-secret"
    chat = {"id": 987654, "username": "leader_test"}

    assert client.post(webhook, json={"message": {"chat": chat, "text": f"/start {code}"}}).status_code == 200
    assert client.post(webhook, json={"message": {"chat": chat, "text": "/newtask"}}).status_code == 200
    users = client.get("/users", headers=headers).json()
    assignee = next(item for item in users if item["email"] == "olesya@elite-task.ru")
    project = next(item for item in client.get("/projects", headers=headers).json() if not item["is_personal"])

    def callback(data: str) -> None:
        response = client.post(
            webhook,
            json={"callback_query": {"id": data, "data": data, "message": {"chat": chat}}},
        )
        assert response.status_code == 200, response.text

    callback("new:search")
    client.post(webhook, json={"message": {"chat": chat, "text": "Олеся"}})
    assert any("Поиск" in message for message in sent)
    callback(f"new:assignee:{assignee['id']}")
    callback(f"new:project:{project['id']}")
    client.post(webhook, json={"message": {"chat": chat, "text": "Подготовить отчёт из Telegram"}})
    callback("new:due:1")
    client.post(webhook, json={"message": {"chat": chat, "text": "2 ч"}})
    callback("new:confirm")

    tasks = client.get("/tasks", headers=login_headers(client, "olesya@elite-task.ru")).json()
    assert any(item["title"] == "Подготовить отчёт из Telegram" for item in tasks)
    assert any("создана" in message for message in sent)
