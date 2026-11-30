from fastapi.testclient import TestClient

from app.config import get_settings
from app.routers import integrations
from tests.conftest import login_headers


def _integration_key(client: TestClient) -> str:
    headers = login_headers(client, "leader@elite-task.ru")
    response = client.post(
        "/integrations/keys", headers=headers, json={"name": "CRM leads"}
    )
    assert response.status_code == 201, response.text
    return response.json()["api_key"]


def test_crm_lead_is_idempotent_before_group_binding(client: TestClient) -> None:
    headers = {"X-API-Key": _integration_key(client)}
    payload = {
        "external_id": "501",
        "full_name": "Тестовый клиент",
        "phone": "+99360000000",
        "email": "client@example.com",
        "direction": "Поступление",
        "crm_url": "https://manager-sl.ru/portal/leads/501/",
        "occurred_at": "2026-11-08T10:00:00Z",
    }
    first = client.post("/integrations/v1/crm/leads", headers=headers, json=payload)
    second = client.post("/integrations/v1/crm/leads", headers=headers, json=payload)
    assert first.status_code == 202, first.text
    assert second.status_code == 202, second.text
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["notified"] is False


def test_group_lead_claim_creates_one_task(client: TestClient, monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "telegram_webhook_secret", "test-secret")
    message_id = 100

    def send(chat_id, text, buttons=None, message_thread_id=None):
        nonlocal message_id
        message_id += 1
        return {"ok": True, "result": {"message_id": message_id}}

    monkeypatch.setattr(integrations, "_send_telegram", send)
    monkeypatch.setattr(
        integrations, "_edit_telegram", lambda *args, **kwargs: {"ok": True}
    )
    monkeypatch.setattr(
        integrations, "_telegram_request", lambda method, payload: {"ok": True}
    )
    monkeypatch.setattr(
        integrations, "_crm_request", lambda path, payload: {"ok": True}
    )
    webhook = "/integrations/telegram/webhook/test-secret"

    def connect(email: str, telegram_id: int) -> None:
        headers = login_headers(client, email)
        link = client.post("/integrations/telegram/link", headers=headers).json()[
            "deep_link"
        ]
        code = link.split("start=", 1)[1]
        response = client.post(
            webhook,
            json={
                "message": {
                    "chat": {"id": telegram_id, "type": "private"},
                    "from": {"id": telegram_id},
                    "text": f"/start {code}",
                }
            },
        )
        assert response.status_code == 200

    connect("leader@elite-task.ru", 7001)
    connect("olesya@elite-task.ru", 7002)
    bound = client.post(
        webhook,
        json={
            "message": {
                "chat": {"id": -100555, "type": "supergroup"},
                "from": {"id": 7001},
                "message_thread_id": 42,
                "text": "/leads_here",
            }
        },
    )
    assert bound.status_code == 200

    lead = client.post(
        "/integrations/v1/crm/leads",
        headers={"X-API-Key": _integration_key(client)},
        json={
            "external_id": "777",
            "full_name": "Новый клиент",
            "phone": "+99361111111",
            "email": "lead@example.com",
            "direction": "Поступление",
            "crm_url": "https://manager-sl.ru/portal/leads/777/",
            "occurred_at": "2026-11-08T10:00:00Z",
        },
    )
    assert lead.status_code == 202, lead.text
    update = {
        "callback_query": {
            "id": "claim-1",
            "from": {"id": 7002},
            "data": f"lead:claim:{lead.json()['id']}",
            "message": {"chat": {"id": -100555, "type": "supergroup"}},
        }
    }
    assert client.post(webhook, json=update).status_code == 200
    assert client.post(webhook, json=update).status_code == 200
    tasks = client.get(
        "/tasks", headers=login_headers(client, "olesya@elite-task.ru")
    ).json()
    matching = [
        item for item in tasks if item["title"] == "Обработать заявку: Новый клиент"
    ]
    assert len(matching) == 1
