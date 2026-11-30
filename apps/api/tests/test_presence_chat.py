"""Чат проекта, уведомления и «беззвучный режим», активность команды, аватарки."""

from tests.helpers import corporate_project, leader, maya, olesya, user_id

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def test_chat_messages_and_notifications(client):
    leader_headers = leader(client)
    olesya_headers = olesya(client)
    root = corporate_project(client, leader_headers)

    # Уведомления лидера до сообщения.
    before = client.get("/notifications", headers=leader_headers).json()
    chat_before = [n for n in before if n["kind"] == "chat"]

    # Олеся пишет в чат проекта.
    response = client.post(
        f"/projects/{root['id']}/messages",
        headers=olesya_headers,
        json={"body": "Всем привет! Документы готовы."},
    )
    assert response.status_code == 201, response.text
    message = response.json()
    assert message["body"] == "Всем привет! Документы готовы."
    assert message["author"]["full_name"] == "Олеся Иванова"

    # Список сообщений виден участнику проекта.
    messages = client.get(f"/projects/{root['id']}/messages", headers=leader_headers).json()
    assert [m["body"] for m in messages] == ["Всем привет! Документы готовы."]

    # Участники получили уведомление о сообщении, автор — нет.
    after = client.get("/notifications", headers=leader_headers).json()
    chat_after = [n for n in after if n["kind"] == "chat"]
    assert len(chat_after) == len(chat_before) + 1
    note = chat_after[0]
    assert note["project_id"] == root["id"]
    assert note["task_id"] is None
    assert "Олеся Иванова" in note["title"]
    olesya_notes = client.get("/notifications", headers=olesya_headers).json()
    assert all(n["kind"] != "chat" for n in olesya_notes)


def test_chat_mute_in_settings(client):
    leader_headers = leader(client)
    maya_headers = maya(client)
    olesya_headers = olesya(client)
    root = corporate_project(client, leader_headers)

    # Майя включает «беззвучный режим» чата в настройках.
    response = client.patch("/auth/me", headers=maya_headers, json={"chat_muted": True})
    assert response.status_code == 200
    assert response.json()["chat_muted"] is True

    before = client.get("/notifications", headers=maya_headers).json()
    client.post(
        f"/projects/{root['id']}/messages",
        headers=olesya_headers,
        json={"body": "Проверка тихого режима"},
    )
    after = client.get("/notifications", headers=maya_headers).json()
    assert [n["id"] for n in after] == [n["id"] for n in before]


def test_chat_only_in_root_project(client):
    leader_headers = leader(client)
    root = corporate_project(client, leader_headers)
    sub = client.post(
        "/projects",
        headers=leader_headers,
        json={"name": "Подпроект без чата", "parent_id": root["id"]},
    ).json()
    response = client.post(
        f"/projects/{sub['id']}/messages",
        headers=leader_headers,
        json={"body": "Тут чата нет"},
    )
    assert response.status_code == 422


def test_presence_leader_only_and_online_flag(client):
    leader_headers = leader(client)
    olesya_headers = olesya(client)

    # Запрос с токеном Олеси обновляет её last_seen — она «в сети».
    olesya_id = user_id(client, olesya_headers)
    response = client.get("/team/presence", headers=leader_headers)
    assert response.status_code == 200, response.text
    entries = response.json()
    assert entries, "Список активности пуст"
    olesya_entry = next(e for e in entries if e["user"]["id"] == olesya_id)
    assert olesya_entry["online"] is True
    assert olesya_entry["last_seen_at"] is not None
    assert olesya_entry["telegram_connected"] is False

    # Обычный менеджер доступа к активности не имеет.
    assert client.get("/team/presence", headers=olesya_headers).status_code == 403


def test_team_tasks_visible_to_leader_not_manager(client):
    leader_headers = leader(client)
    olesya_headers = olesya(client)
    maya_headers = maya(client)
    maya_id = user_id(client, maya_headers)

    # Руководитель видит задачи сотрудника.
    response = client.get(f"/team/{maya_id}/tasks", headers=leader_headers)
    assert response.status_code == 200

    # Другой менеджер — нет.
    response = client.get(f"/team/{maya_id}/tasks", headers=olesya_headers)
    assert response.status_code == 403


def test_avatar_upload_and_fetch(client):
    olesya_headers = olesya(client)
    token = olesya_headers["Authorization"].removeprefix("Bearer ")

    response = client.post(
        "/users/me/avatar",
        headers=olesya_headers,
        files={"file": ("avatar.png", PNG_BYTES, "image/png")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["has_avatar"] is True

    olesya_id = user_id(client, olesya_headers)
    fetched = client.get(f"/users/{olesya_id}/avatar", params={"token": token})
    assert fetched.status_code == 200
    assert fetched.headers["content-type"] == "image/png"

    # Без токена аватарку не отдаём.
    assert client.get(f"/users/{olesya_id}/avatar").status_code == 401

    # Не-изображение отклоняем.
    response = client.post(
        "/users/me/avatar",
        headers=olesya_headers,
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert response.status_code == 415
