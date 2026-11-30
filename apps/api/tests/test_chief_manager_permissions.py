from fastapi.testclient import TestClient

from tests.conftest import login_headers
from tests.helpers import corporate_project, leader, olesya, user_id


def create_chief(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/admin/users",
        headers=leader(client),
        json={
            "email": "chief@example.com",
            "password": "Chief12345",
            "full_name": "Главный Менеджер",
            "role": "chief_manager",
        },
    )
    assert response.status_code == 201, response.text
    return login_headers(client, "chief@example.com", "Chief12345")


def test_chief_creates_project_and_task_but_not_users(client: TestClient) -> None:
    headers = create_chief(client)
    employee_id = user_id(client, olesya(client))
    project = client.post(
        "/projects",
        headers=headers,
        json={"name": "Проект главного менеджера", "member_ids": [employee_id]},
    )
    assert project.status_code == 201, project.text
    task = client.post(
        "/tasks",
        headers=headers,
        json={
            "project_id": project.json()["id"],
            "title": "Назначенная задача",
            "primary_assignee_id": employee_id,
        },
    )
    assert task.status_code == 201, task.text
    assert client.get("/team/summary", headers=headers).status_code == 200
    assert client.get("/admin/users", headers=headers).status_code == 403


def test_regular_employee_cannot_create_server_work(client: TestClient) -> None:
    headers = olesya(client)
    project = corporate_project(client, headers)
    me = user_id(client, headers)
    assert client.post("/projects", headers=headers, json={"name": "Локальный"}).status_code == 403
    assert client.post(
        "/tasks",
        headers=headers,
        json={"project_id": project["id"], "title": "Сам себе", "primary_assignee_id": me},
    ).status_code == 403


def test_only_chief_manager_can_assign_task_to_leader(client: TestClient) -> None:
    chief = create_chief(client)
    leader_headers = leader(client)
    leader_id = user_id(client, leader_headers)
    project = client.post(
        "/projects",
        headers=chief,
        json={"name": "Поручения руководителю", "member_ids": [leader_id]},
    )
    assert project.status_code == 201, project.text
    assigned = client.post(
        "/tasks",
        headers=chief,
        json={
            "project_id": project.json()["id"],
            "title": "Согласовать стратегию",
            "primary_assignee_id": leader_id,
        },
    )
    assert assigned.status_code == 201, assigned.text

    employee = olesya(client)
    blocked = client.post(
        "/tasks",
        headers=employee,
        json={
            "project_id": project.json()["id"],
            "title": "Недопустимое поручение",
            "primary_assignee_id": leader_id,
        },
    )
    assert blocked.status_code == 403


def test_company_event_visible_to_corporate_staff(client: TestClient) -> None:
    created = client.post(
        "/calendar/events",
        headers=leader(client),
        json={
            "title": "Общее собрание",
            "starts_at": "2026-12-01T09:00:00+03:00",
            "scope": "company",
        },
    )
    assert created.status_code == 201, created.text
    items = client.get(
        "/calendar",
        headers=olesya(client),
        params={"from": "2026-12-01", "to": "2026-12-01"},
    ).json()["items"]
    assert any(item["title"] == "Общее собрание" for item in items)


def test_overdue_action_requires_reason(client: TestClient) -> None:
    headers = olesya(client)
    overdue = next(
        item
        for item in client.get("/tasks", headers=headers, params={"view": "overdue"}).json()
        if item["primary_assignee"]["id"] == user_id(client, headers)
    )
    blocked = client.patch(f"/tasks/{overdue['id']}", headers=headers, json={"status": "review"})
    assert blocked.status_code == 422
    done = client.patch(
        f"/tasks/{overdue['id']}",
        headers=headers,
        json={"status": "review", "overdue_reason": "Ждали данные от подрядчика"},
    )
    assert done.status_code == 200, done.text
    assert done.json()["overdue_reason"] == "Ждали данные от подрядчика"
