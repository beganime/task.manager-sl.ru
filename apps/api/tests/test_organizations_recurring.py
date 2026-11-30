"""Компании, массовые задачи, повторяющиеся шаблоны и журнал доставки."""

from datetime import UTC, datetime, timedelta

from tests.helpers import corporate_project, leader, maya, olesya, user_id


def test_superadmin_sees_organizations_and_others_do_not(client):
    leader_headers = leader(client)
    # Руководитель Students Life после миграции — суперадмин платформы.
    me = client.get("/auth/me", headers=leader_headers).json()
    assert me["is_superadmin"] is True
    assert me["organization"]["name"] == "Students Life"

    response = client.post(
        "/organizations",
        headers=leader_headers,
        json={"name": "Кофейня Мира", "primary_color": "#3366FF"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["primary_color"] == "#3366FF"

    listed = client.get("/organizations", headers=leader_headers)
    assert listed.status_code == 200
    assert {org["name"] for org in listed.json()} >= {"Students Life", "Кофейня Мира"}

    # Обычный сотрудник компаниями управлять не может.
    maya_headers = maya(client)
    assert client.get("/organizations", headers=maya_headers).status_code == 403


def test_organization_isolation_for_users_and_projects(client):
    leader_headers = leader(client)
    # Вторая компания со своим руководителем.
    org = client.post(
        "/organizations", headers=leader_headers, json={"name": "ТехноПарк"}
    ).json()
    created = client.post(
        "/admin/users",
        headers=leader_headers,
        json={
            "email": "boss@technopark.ru",
            "password": "secret123",
            "full_name": "Босс ТехноПарка",
            "role": "leader",
        },
    )
    assert created.status_code == 201, created.text
    boss_id = created.json()["id"]
    # Переносим нового руководителя в его компанию напрямую (служебной операции в API нет).
    import asyncio

    from tests import conftest
    from app.models import User

    async def _move():
        async with conftest.session_factory() as session:
            user = await session.get(User, boss_id)
            user.organization_id = org["id"]
            await session.commit()

    asyncio.run(_move())

    from tests.conftest import login_headers

    boss_headers = login_headers(client, "boss@technopark.ru", password="secret123")
    # Руководитель ТехноПарка не видит проекты Students Life.
    projects = client.get("/projects", headers=boss_headers).json()
    assert projects == []
    # И не видит сотрудников Students Life в справочнике.
    users = client.get("/users", headers=boss_headers).json()
    emails = {item["email"] for item in users if item.get("email")}
    assert "olesya@elite-task.ru" not in emails


def test_bulk_create_assigns_everyone(client):
    leader_headers = leader(client)
    project = corporate_project(client, leader_headers)
    olesya_id = user_id(client, olesya(client))
    maya_id = user_id(client, maya(client))

    response = client.post(
        "/tasks/bulk",
        headers=leader_headers,
        json={
            "project_id": project["id"],
            "title": "Проверить ответы клиентов",
            "assignee_ids": [olesya_id, maya_id],
            "priority": "high",
        },
    )
    assert response.status_code == 201, response.text
    tasks = response.json()
    assert len(tasks) == 2
    assert {task["primary_assignee"]["id"] for task in tasks} == {olesya_id, maya_id}

    # Обычный сотрудник массово задачи в корпоративном проекте не создаёт.
    assert (
        client.post(
            "/tasks/bulk",
            headers=maya(client),
            json={"project_id": project["id"], "title": "Тест", "assignee_ids": [olesya_id]},
        ).status_code
        == 403
    )


def test_recurring_template_materializes_tasks(client):
    leader_headers = leader(client)
    project = corporate_project(client, leader_headers)
    maya_id = user_id(client, maya(client))

    response = client.post(
        "/recurring",
        headers=leader_headers,
        json={
            "project_id": project["id"],
            "title": "Ежедневная сверка почты",
            "assignee_ids": [maya_id],
            "interval": "daily",
        },
    )
    assert response.status_code == 201, response.text
    template_id = response.json()["id"]

    # Материализуем просроченные шаблоны напрямую (фоновый цикл в тестах не крутится).
    import asyncio

    from app.routers.recurring import materialize_due_templates
    from tests import conftest

    async def _run():
        async with conftest.session_factory() as session:
            return await materialize_due_templates(session)

    assert asyncio.run(_run()) == 1

    tasks = client.get(
        f"/projects/{project['id']}/tasks", headers=leader_headers
    ).json()
    assert any(task["title"] == "Ежедневная сверка почты" for task in tasks)

    # Отключаем шаблон.
    assert client.delete(f"/recurring/{template_id}", headers=leader_headers).status_code == 204
    assert asyncio.run(_run()) == 0


def test_presence_includes_open_task_counts(client):
    leader_headers = leader(client)
    entries = client.get("/team/presence", headers=leader_headers).json()
    assert entries
    assert all("open_tasks" in entry for entry in entries)


def test_push_delivery_log_endpoint(client):
    leader_headers = leader(client)
    project = corporate_project(client, leader_headers)
    maya_id = user_id(client, maya(client))
    # Создаём задачу — уходит уведомление, строки журнала фиксируют каналы.
    response = client.post(
        "/tasks",
        headers=leader_headers,
        json={
            "project_id": project["id"],
            "title": "Задача для журнала доставки",
            "primary_assignee_id": maya_id,
        },
    )
    assert response.status_code == 201, response.text

    deliveries = client.get("/admin/push-deliveries", headers=leader_headers)
    assert deliveries.status_code == 200, deliveries.text
    # Заголовок доставки — заголовок уведомления, а не задачи; ищем по исполнителю.
    assert any(item["user_id"] == maya_id for item in deliveries.json())

    telegram = client.get("/admin/telegram-status", headers=leader_headers)
    assert telegram.status_code == 200
    assert all("telegram_connected" in item for item in telegram.json())


def test_superadmin_role_manages_companies_and_plain_leader_cannot(client):
    leader_headers = leader(client)  # в демо-сиде у руководителя стоит флаг платформенного админа

    # Создаём пользователя с ролью superadmin — ей доступны компании без флага.
    created = client.post(
        "/admin/users",
        headers=leader_headers,
        json={
            "email": "root@platform.ru",
            "password": "secret123",
            "full_name": "Владелец Платформы",
            "role": "superadmin",
        },
    )
    assert created.status_code == 201, created.text

    from tests.conftest import login_headers

    root_headers = login_headers(client, "root@platform.ru", password="secret123")
    me = client.get("/auth/me", headers=root_headers).json()
    assert me["role"] == "superadmin"
    assert me["is_superadmin"] is True
    assert client.get("/organizations", headers=root_headers).status_code == 200

    # Обычный руководитель без платформенных прав компаниями управлять не может.
    created2 = client.post(
        "/admin/users",
        headers=leader_headers,
        json={
            "email": "leader2@sl.ru",
            "password": "secret123",
            "full_name": "Второй Руководитель",
            "role": "leader",
        },
    )
    assert created2.status_code == 201, created2.text
    leader2_headers = login_headers(client, "leader2@sl.ru", password="secret123")
    assert client.get("/organizations", headers=leader2_headers).status_code == 403

    # И назначить роль superadmin он тоже не вправе.
    assert (
        client.post(
            "/admin/users",
            headers=leader2_headers,
            json={
                "email": "intruder@sl.ru",
                "password": "secret123",
                "full_name": "Нарушитель Прав",
                "role": "superadmin",
            },
        ).status_code
        == 403
    )
