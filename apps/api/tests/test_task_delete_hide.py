"""Мягкое удаление и персональное скрытие задач."""

from fastapi.testclient import TestClient

from tests.helpers import corporate_project, leader, mira, olesya, user_id


def _create_task(client: TestClient, headers: dict[str, str], title: str, **extra) -> dict:
    project = corporate_project(client, headers)
    assignee = user_id(client, headers)
    response = client.post(
        "/tasks",
        headers=headers,
        json={
            "project_id": project["id"],
            "title": title,
            "primary_assignee_id": assignee,
            **extra,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_delete_task_hides_it_everywhere(client: TestClient) -> None:
    headers = leader(client)
    task = _create_task(client, headers, "Удалить меня")
    subtask = _create_task(client, headers, "Подзадача", parent_task_id=task["id"])

    assert client.delete(f"/tasks/{task['id']}", headers=headers).status_code == 204
    assert client.get(f"/tasks/{task['id']}", headers=headers).status_code == 404
    # Подзадачи удаляются вместе с родителем.
    assert client.get(f"/tasks/{subtask['id']}", headers=headers).status_code == 404

    my_tasks = client.get("/tasks", headers=headers).json()
    assert all(item["id"] != task["id"] for item in my_tasks)
    project = corporate_project(client, headers)
    project_tasks = client.get(f"/projects/{project['id']}/tasks", headers=headers).json()
    assert all(item["id"] != task["id"] for item in project_tasks)
    found = client.get("/search", headers=headers, params={"query": "Удалить меня"}).json()
    assert found["tasks"] == []


def test_manager_cannot_delete_corporate_task(client: TestClient) -> None:
    headers = leader(client)
    task = _create_task(client, headers, "Чужая задача")
    manager_headers = olesya(client)
    # Задача Олесе не назначена — она её даже не видит.
    assert client.delete(f"/tasks/{task['id']}", headers=manager_headers).status_code == 404
    # А назначенную менеджером корпоративную задачу удалить может только руководство.
    olesya_id = user_id(client, manager_headers)
    assigned = _create_task(client, headers, "Назначенная Олесе", primary_assignee_id=olesya_id)
    assert client.delete(f"/tasks/{assigned['id']}", headers=manager_headers).status_code == 403
    assert client.get(f"/tasks/{assigned['id']}", headers=headers).status_code == 200


def test_personal_creator_can_delete_own_task(client: TestClient) -> None:
    headers = mira(client)
    task = client.get("/tasks", headers=headers).json()[0]
    assert client.delete(f"/tasks/{task['id']}", headers=headers).status_code == 204
    assert client.get(f"/tasks/{task['id']}", headers=headers).status_code == 404
    remaining = client.get("/tasks", headers=headers).json()
    assert all(item["id"] != task["id"] for item in remaining)


def test_hide_and_unhide_task(client: TestClient) -> None:
    headers = olesya(client)
    task = client.get("/tasks", headers=headers).json()[0]

    assert client.post(f"/tasks/{task['id']}/hide", headers=headers).status_code == 204
    visible = client.get("/tasks", headers=headers).json()
    assert all(item["id"] != task["id"] for item in visible)

    hidden = client.get("/tasks", headers=headers, params={"view": "hidden"}).json()
    assert [item["id"] for item in hidden] == [task["id"]]
    assert hidden[0]["is_hidden"] is True

    # Скрытие не влияет на остальных: руководитель по-прежнему видит задачу в проекте.
    leader_headers = leader(client)
    project_tasks = client.get(
        f"/projects/{task['project_id']}/tasks", headers=leader_headers
    ).json()
    assert any(item["id"] == task["id"] for item in project_tasks)

    assert client.post(f"/tasks/{task['id']}/unhide", headers=headers).status_code == 204
    restored = client.get("/tasks", headers=headers).json()
    assert any(item["id"] == task["id"] for item in restored)


def test_hide_is_idempotent_and_scoped(client: TestClient) -> None:
    headers = olesya(client)
    task = client.get("/tasks", headers=headers).json()[0]
    assert client.post(f"/tasks/{task['id']}/hide", headers=headers).status_code == 204
    assert client.post(f"/tasks/{task['id']}/hide", headers=headers).status_code == 204
    assert client.post(f"/tasks/{task['id']}/unhide", headers=headers).status_code == 204
    assert client.post(f"/tasks/{task['id']}/unhide", headers=headers).status_code == 204
    # Карточка задачи сообщает флаг скрытия только для текущего пользователя.
    detail = client.get(f"/tasks/{task['id']}", headers=headers).json()
    assert detail["is_hidden"] is False
