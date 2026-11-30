from fastapi.testclient import TestClient

from app.routers import public
from tests.helpers import leader, olesya


def test_tester_application_public_form_and_admin_crud(
    client: TestClient, monkeypatch
) -> None:
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(public, "_send_telegram", lambda chat_id, text: sent.append((chat_id, text)))
    created = client.post(
        "/public/tester-applications",
        json={
            "full_name": "Иван Тестировщик",
            "email": "tester@example.com",
            "country": "Россия",
            "city": "Казань",
            "comment": "Готов тестировать Android",
            "locale": "ru",
            "website": "",
        },
    )
    assert created.status_code == 201, created.text
    application_id = created.json()["id"]
    assert client.get("/admin/tester-applications", headers=olesya(client)).status_code == 403
    items = client.get("/admin/tester-applications", headers=leader(client))
    assert items.status_code == 200
    assert items.json()[0]["email"] == "tester@example.com"
    updated = client.patch(
        f"/admin/tester-applications/{application_id}",
        headers=leader(client),
        json={"status": "accepted"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "accepted"
    assert client.delete(
        f"/admin/tester-applications/{application_id}", headers=leader(client)
    ).status_code == 204


def test_tester_application_rejects_active_duplicate(client: TestClient) -> None:
    payload = {
        "full_name": "Test User",
        "email": "duplicate@example.com",
        "country": "USA",
        "city": "Boston",
        "comment": "",
        "locale": "en",
    }
    assert client.post("/public/tester-applications", json=payload).status_code == 201
    assert client.post("/public/tester-applications", json=payload).status_code == 409
