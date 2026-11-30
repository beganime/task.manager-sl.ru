from fastapi.testclient import TestClient

from tests.conftest import login_headers
from tests.helpers import leader, mira, olesya, user_id


def test_admin_panel_page_and_role_guard(client: TestClient) -> None:
    page = client.get("/admin-panel")
    assert page.status_code == 200
    assert "Elite Task — Панель управления" in page.text

    assert client.get("/admin/analytics", headers=olesya(client)).status_code == 403
    assert client.get("/admin/analytics", headers=mira(client)).status_code == 403

    analytics = client.get("/admin/analytics", headers=leader(client))
    assert analytics.status_code == 200
    assert analytics.json()["kpis"]["active_employees"] >= 4
    assert analytics.json()["employees"]


def test_admin_user_crud_and_role_boundaries(client: TestClient) -> None:
    leader_headers = leader(client)
    leader_id = user_id(client, leader_headers)
    created = client.post(
        "/admin/users",
        headers=leader_headers,
        json={
            "email": "analyst@example.com",
            "password": "Temporary123",
            "full_name": "Бизнес Аналитик",
            "role": "manager",
            "manager_id": leader_id,
            "workday_minutes": 420,
        },
    )
    assert created.status_code == 201, created.text
    created_user = created.json()
    assert created_user["manager_id"] == leader_id

    updated = client.patch(
        f"/admin/users/{created_user['id']}",
        headers=leader_headers,
        json={"full_name": "Старший Аналитик", "workday_minutes": 450},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["full_name"] == "Старший Аналитик"

    personal_id = user_id(client, mira(client))
    personal_conversion = client.patch(
        f"/admin/users/{personal_id}",
        headers=leader_headers,
        json={"role": "manager", "manager_id": leader_id},
    )
    assert personal_conversion.status_code == 422

    admin_headers = login_headers(client, "admin@elite-task.ru")
    forbidden_leader = client.post(
        "/admin/users",
        headers=admin_headers,
        json={
            "email": "new-leader@example.com",
            "password": "Temporary123",
            "full_name": "Новый Руководитель",
            "role": "leader",
        },
    )
    assert forbidden_leader.status_code == 403

    deleted = client.delete(f"/admin/users/{created_user['id']}", headers=leader_headers)
    assert deleted.status_code == 204
    users = client.get("/admin/users", headers=leader_headers).json()
    assert next(item for item in users if item["id"] == created_user["id"])["is_active"] is False


def test_admin_project_task_crud_and_personal_privacy(client: TestClient) -> None:
    headers = leader(client)
    personal_project_ids = {
        item["id"]
        for item in client.get("/projects", headers=mira(client)).json()
        if item["is_personal"]
    }
    leader_id = user_id(client, headers)
    employees = client.get("/admin/users", headers=headers).json()
    assignee_id = next(item["id"] for item in employees if item["role"] == "manager")

    created_project = client.post(
        "/admin/projects",
        headers=headers,
        json={
            "name": "Аналитика продаж",
            "description": "Портфель управленческих отчётов",
            "owner_id": leader_id,
            "member_ids": [assignee_id],
            "color": "#F07A2B",
        },
    )
    assert created_project.status_code == 201, created_project.text
    project = created_project.json()
    assert set(project["member_ids"]) == {leader_id, assignee_id}

    created_task = client.post(
        "/admin/tasks",
        headers=headers,
        json={
            "project_id": project["id"],
            "title": "Собрать воронку продаж",
            "description": "Сверить план и факт",
            "primary_assignee_id": assignee_id,
            "priority": "high",
            "estimate_minutes": 90,
            "tags": ["analytics", "sales"],
        },
    )
    assert created_task.status_code == 201, created_task.text
    task = created_task.json()
    assert task["project_name"] == "Аналитика продаж"
    assert task["tags"] == ["analytics", "sales"]

    updated_task = client.patch(
        f"/admin/tasks/{task['id']}",
        headers=headers,
        json={"status": "done", "priority": "critical"},
    )
    assert updated_task.status_code == 200, updated_task.text
    assert updated_task.json()["status"] == "done"

    projects = client.get("/admin/projects", headers=headers).json()
    tasks = client.get("/admin/tasks", headers=headers).json()
    assert personal_project_ids.isdisjoint(item["id"] for item in projects)
    assert personal_project_ids.isdisjoint(item["project_id"] for item in tasks)

    assert client.delete(f"/admin/tasks/{task['id']}", headers=headers).status_code == 204
    assert client.delete(f"/admin/projects/{project['id']}", headers=headers).status_code == 204
    archived = client.get("/admin/projects", headers=headers).json()
    assert next(item for item in archived if item["id"] == project["id"])["is_archived"] is True
