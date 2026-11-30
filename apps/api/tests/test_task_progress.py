from fastapi.testclient import TestClient

from tests.helpers import corporate_project, leader, maya, olesya, user_id


def test_progress_is_personal_and_leadership_sees_team_breakdown(client: TestClient) -> None:
    leader_headers = leader(client)
    olesya_headers = olesya(client)
    maya_headers = maya(client)
    project = corporate_project(client, leader_headers)
    olesya_id = user_id(client, olesya_headers)
    maya_id = user_id(client, maya_headers)

    created = client.post(
        "/tasks",
        headers=leader_headers,
        json={
            "project_id": project["id"],
            "title": "Проверка персонального счётчика",
            "primary_assignee_id": olesya_id,
            "collaborator_ids": [maya_id],
        },
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]

    first = client.post(f"/tasks/{task_id}/progress/1", headers=olesya_headers)
    second = client.post(f"/tasks/{task_id}/progress/1", headers=olesya_headers)
    maya_result = client.post(f"/tasks/{task_id}/progress/1", headers=maya_headers)
    assert first.status_code == second.status_code == maya_result.status_code == 200
    assert second.json()["my_progress_count"] == 2
    assert second.json()["progress_by_employee"] == []
    assert maya_result.json()["my_progress_count"] == 1
    assert maya_result.json()["progress_by_employee"] == []

    leadership_view = client.get(f"/tasks/{task_id}", headers=leader_headers)
    assert leadership_view.status_code == 200
    counts = {
        item["user_id"]: item["count"]
        for item in leadership_view.json()["progress_by_employee"]
    }
    assert counts == {olesya_id: 2, maya_id: 1}

    analytics = client.get("/admin/analytics", headers=leader_headers)
    assert analytics.status_code == 200
    recent = next(item for item in analytics.json()["recent_tasks"] if item["id"] == task_id)
    assert recent["total_progress"] == 3
    assert {item["user_id"]: item["count"] for item in recent["progress_by_employee"]} == counts


def test_progress_never_becomes_negative_and_rejects_invalid_step(client: TestClient) -> None:
    headers = olesya(client)
    task = client.get("/tasks", headers=headers).json()[0]

    result = client.post(f"/tasks/{task['id']}/progress/-1", headers=headers)
    assert result.status_code == 200
    assert result.json()["my_progress_count"] == 0

    invalid = client.post(f"/tasks/{task['id']}/progress/2", headers=headers)
    assert invalid.status_code == 422
