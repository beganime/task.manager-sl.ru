"""Подпроекты: два уровня вложенности, наследование доступа и участников."""

from tests.helpers import corporate_project, leader, mira, olesya, user_id


def test_employee_creates_two_levels_and_third_is_rejected(client):
    leader_headers = leader(client)
    olesya_headers = olesya(client)
    root = corporate_project(client, leader_headers)

    # Обычный сотрудник (менеджер) создаёт подпроект внутри проекта компании.
    response = client.post(
        "/projects",
        headers=olesya_headers,
        json={"name": "Подпроект Олеси", "parent_id": root["id"]},
    )
    assert response.status_code == 201, response.text
    sub = response.json()
    assert sub["parent_id"] == root["id"]
    # «Личность» и участники наследуются от корня.
    assert sub["is_personal"] is False
    assert set(sub["member_ids"]) == set(root["member_ids"])

    # Второй уровень — подподпроект.
    response = client.post(
        "/projects",
        headers=olesya_headers,
        json={"name": "Подподпроект", "parent_id": sub["id"]},
    )
    assert response.status_code == 201, response.text
    sub_sub = response.json()
    assert sub_sub["parent_id"] == sub["id"]

    # Третий уровень запрещён.
    response = client.post(
        "/projects",
        headers=olesya_headers,
        json={"name": "Слишком глубоко", "parent_id": sub_sub["id"]},
    )
    assert response.status_code == 422

    # Оба уровня видны сотруднику в общем списке проектов.
    names = {p["name"] for p in client.get("/projects", headers=olesya_headers).json()}
    assert {"Подпроект Олеси", "Подподпроект"} <= names


def test_subproject_inherits_access_and_tasks_work(client):
    leader_headers = leader(client)
    olesya_headers = olesya(client)
    mira_headers = mira(client)
    root = corporate_project(client, leader_headers)

    sub = client.post(
        "/projects",
        headers=leader_headers,
        json={"name": "Филиал СПб", "parent_id": root["id"]},
    ).json()

    # Личный аккаунт корпоративный подпроект не видит (403 — как и к корню).
    mira_projects = client.get("/projects", headers=mira_headers).json()
    assert all(p["id"] != sub["id"] for p in mira_projects)
    assert client.get(f"/projects/{sub['id']}", headers=mira_headers).status_code == 403

    # Руководитель ставит задачу в подпроекте, исполнитель её видит.
    olesya_id = user_id(client, olesya_headers)
    task = client.post(
        "/tasks",
        headers=leader_headers,
        json={
            "project_id": sub["id"],
            "title": "Задача в подпроекте",
            "primary_assignee_id": olesya_id,
        },
    )
    assert task.status_code == 201, task.text
    sub_tasks = client.get(f"/projects/{sub['id']}/tasks", headers=olesya_headers).json()
    assert [item["title"] for item in sub_tasks] == ["Задача в подпроекте"]

    # Участники подпроекта — это участники корня.
    root_members = client.get(f"/projects/{root['id']}/members", headers=olesya_headers).json()
    sub_members = client.get(f"/projects/{sub['id']}/members", headers=olesya_headers).json()
    assert {m["id"] for m in root_members} == {m["id"] for m in sub_members}


def test_subproject_requires_access_and_blocks_strangers(client):
    leader_headers = leader(client)
    mira_headers = mira(client)
    root = corporate_project(client, leader_headers)

    # Личный аккаунт не может создать подпроект в чужом корпоративном проекте.
    response = client.post(
        "/projects",
        headers=mira_headers,
        json={"name": "Чужой подпроект", "parent_id": root["id"]},
    )
    assert response.status_code == 403


def test_personal_project_creation_open_to_employees(client):
    olesya_headers = olesya(client)

    # Корпоративный проект менеджеру по-прежнему запрещён…
    response = client.post(
        "/projects",
        headers=olesya_headers,
        json={"name": "Свой корпоративный", "is_personal": False},
    )
    assert response.status_code == 403

    # …а личный теперь доступен любому сотруднику (туда синхронизируются
    # локальные задачи с устройства).
    response = client.post(
        "/projects",
        headers=olesya_headers,
        json={"name": "Личное Олеси", "is_personal": True},
    )
    assert response.status_code == 201, response.text
    project = response.json()
    assert project["is_personal"] is True

    # В личном проекте менеджер может создать задачу на себя.
    olesya_id = user_id(client, olesya_headers)
    task = client.post(
        "/tasks",
        headers=olesya_headers,
        json={
            "project_id": project["id"],
            "title": "Личная задача",
            "primary_assignee_id": olesya_id,
        },
    )
    assert task.status_code == 201, task.text

    # В корпоративном проекте менеджер задачи по-прежнему не создаёт.
    root = corporate_project(client, leader(client))
    task = client.post(
        "/tasks",
        headers=olesya_headers,
        json={
            "project_id": root["id"],
            "title": "Корпоративная от менеджера",
            "primary_assignee_id": olesya_id,
        },
    )
    assert task.status_code == 403
