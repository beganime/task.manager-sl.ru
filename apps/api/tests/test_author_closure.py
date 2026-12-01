import asyncio

import pytest

from app.config import get_settings
from app.enums import UserRole
from app.models import User
from app.routers import integrations
from tests import conftest
from tests.helpers import corporate_project, leader, maya, olesya, user_id


@pytest.mark.parametrize(
    "role,flag",
    [(UserRole.CHIEF_MANAGER, False), (UserRole.CHIEF_MANAGER, True), (UserRole.SUPERADMIN, False)],
)
def test_author_root_protection_api_and_telegram(client, monkeypatch, role, flag):
    boss, collaborator, assignee = leader(client), olesya(client), maya(client)
    project = corporate_project(client, boss)
    owner_id = user_id(client, boss)

    async def set_role():
        async with conftest.session_factory() as s:
            u = await s.get(User, owner_id)
            u.role = role
            u.is_superadmin = flag
            await s.commit()

    payload = {
        "project_id": project["id"],
        "title": "Protected root",
        "primary_assignee_id": user_id(client, assignee),
        "collaborator_ids": [user_id(client, collaborator)],
        "due_at": "2099-01-01T12:00:00Z",
    }
    response = client.post("/tasks", headers=boss, json=payload)
    assert response.status_code == 201, response.text
    root = response.json()
    rid = root["id"]
    child = client.post(
        "/tasks",
        headers=boss,
        json={**payload, "parent_task_id": rid, "title": "Independent subtask"},
    ).json()
    asyncio.run(set_role())
    assert root["can_close"] is True
    assert client.get(f"/tasks/{rid}", headers=collaborator).json()["can_close"] is False
    for headers in (collaborator, assignee):
        for status in ("done", "cancelled"):
            assert (
                client.patch(f"/tasks/{rid}", headers=headers, json={"status": status}).status_code
                == 403
            )
        assert (
            client.patch(
                f"/tasks/{rid}",
                headers=headers,
                json={"parent_task_id": child["id"], "status": "done"},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/tasks/{rid}", headers=headers, json={"parent_task_id": child["id"]}
            ).status_code
            == 403
        )
    assert (
        client.patch(
            f"/tasks/{child['id']}", headers=collaborator, json={"status": "done"}
        ).status_code
        == 200
    )
    assert client.get(f"/tasks/{rid}", headers=boss).json()["status"] == "new"
    assert (
        client.patch(f"/tasks/{rid}", headers=collaborator, json={"status": "review"}).status_code
        == 200
    )
    monkeypatch.setattr(get_settings(), "telegram_webhook_secret", "closure-secret")
    monkeypatch.setattr(integrations, "_send_telegram", lambda *args, **kwargs: None)
    monkeypatch.setattr(integrations, "_telegram_request", lambda *args, **kwargs: {"ok": True})
    code = (
        client.post("/integrations/telegram/link", headers=assignee)
        .json()["deep_link"]
        .split("start=")[1]
    )
    webhook = "/integrations/telegram/webhook/closure-secret"
    chat = {"id": 723123, "type": "private"}
    assert (
        client.post(
            webhook,
            json={"message": {"chat": chat, "from": {"id": 723123}, "text": "/start " + code}},
        ).status_code
        == 200
    )
    callback = {
        "callback_query": {
            "id": "close",
            "from": {"id": 723123},
            "data": f"task:done:{rid}",
            "message": {"chat": chat},
        }
    }
    assert client.post(webhook, json=callback).status_code == 200
    assert client.get(f"/tasks/{rid}", headers=boss).json()["status"] == "review"
    assert (
        client.patch(
            f"/tasks/{rid}", headers=boss, json={"due_at": "2020-01-01T12:00:00Z"}
        ).status_code
        == 200
    )
    assert client.post(webhook, json=callback).status_code == 200
    assert (
        client.post(
            webhook,
            json={
                "message": {
                    "chat": chat,
                    "from": {"id": 723123},
                    "text": "Waiting for author review",
                }
            },
        ).status_code
        == 200
    )
    assert client.get(f"/tasks/{rid}", headers=boss).json()["status"] == "review"
    # A collaborator can complete a subtask through the bot independently.
    child_id = child['id']
    assert client.patch(f'/tasks/{child_id}', headers=boss, json={'status':'in_progress'}).status_code == 200
    col_code = client.post('/integrations/telegram/link', headers=collaborator).json()['deep_link'].split('start=')[1]
    col_chat = {'id':723124, 'type':'private'}
    assert client.post(webhook, json={'message':{'chat':col_chat,'from':{'id':723124},'text':'/start '+col_code}}).status_code == 200
    assert client.post(webhook, json={'callback_query':{'id':'child-close','from':{'id':723124},'data':f'task:done:{child_id}','message':{'chat':col_chat}}}).status_code == 200
    assert client.get(f'/tasks/{child_id}', headers=boss).json()['status'] == 'done'
    assert client.patch(f"/tasks/{rid}", headers=boss, json={"status": "done"}).status_code == 200


@pytest.mark.parametrize("role,flag", [(UserRole.CHIEF_MANAGER, True), (UserRole.SUPERADMIN, False)])
def test_platform_authors_have_no_other_admin_override(role, flag):
    from app.services.access import can_close_root_task
    creator = User(id=4, role=role, is_superadmin=flag)
    other_admin = User(id=1, role=UserRole.SUPERADMIN, is_superadmin=True)
    assert can_close_root_task(creator, creator)
    assert not can_close_root_task(other_admin, creator)
