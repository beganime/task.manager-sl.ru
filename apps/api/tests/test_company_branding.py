from app.config import get_settings
from tests.conftest import login_headers
from tests.helpers import leader, register


def test_mascot_is_opt_in_for_one_company(client, monkeypatch):
    owner = leader(client)
    profile = client.get("/auth/me", headers=owner).json()
    settings = get_settings()
    monkeypatch.setattr(settings, "students_life_mascot_org_id", None)
    assert client.get("/auth/me", headers=owner).json()["show_cat_mascot"] is False
    monkeypatch.setattr(settings, "students_life_mascot_org_id", profile["organization"]["id"])
    login = client.post(
        "/auth/login", json={"email": "maya@elite-task.ru", "password": "demo12345"}
    )
    assert login.json()["user"]["show_cat_mascot"] is True
    org = client.post("/organizations", headers=owner, json={"name": "Другой офис"}).json()
    account = {
        "email": "neutral@example.com",
        "password": "DemoPassword123",
        "role": "admin",
        "organization_id": org["id"],
        "full_name": "Администратор офиса",
    }
    assert client.post("/admin/users", headers=owner, json=account).status_code == 201
    other = login_headers(client, account["email"], account["password"])
    assert client.get("/auth/me", headers=other).json()["show_cat_mascot"] is False
    personal = register(client, "personal-brand@example.com")
    assert client.get("/auth/me", headers=personal).json()["show_cat_mascot"] is False
