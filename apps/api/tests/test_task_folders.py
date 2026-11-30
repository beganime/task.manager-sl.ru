from tests.helpers import corporate_project, leader, maya, olesya, user_id


def test_personal_folder_isolation_and_lifecycle(client):
    a, b = olesya(client), maya(client)
    boss = leader(client)
    p = corporate_project(client, boss)
    task = client.post(
        "/tasks",
        headers=boss,
        json={
            "project_id": p["id"],
            "title": "Shared folders test",
            "primary_assignee_id": user_id(client, a),
            "collaborator_ids": [user_id(client, b)],
        },
    ).json()
    f = client.post("/tasks/folders", headers=a, json={"name": "  My folder  "}).json()
    assert f["name"] == "My folder"
    assert client.get("/tasks/folders", headers=b).json() == []
    assert (
        client.patch(
            f"/tasks/{task['id']}/folder", headers=b, json={"folder_id": f["id"]}
        ).status_code
        == 404
    )
    assert client.get(f"/tasks?folder={f['id']}", headers=b).status_code == 404
    assert (
        client.patch(
            f"/tasks/{task['id']}/folder", headers=a, json={"folder_id": f["id"]}
        ).status_code
        == 204
    )
    rows = client.get(f"/tasks?folder={f['id']}", headers=a).json()
    assert [r["id"] for r in rows] == [task["id"]]
    assert rows[0]["folder_id"] == f["id"]
    assert (
        next(r for r in client.get("/tasks", headers=b).json() if r["id"] == task["id"])[
            "folder_id"
        ]
        is None
    )
    assert (
        client.patch(f"/tasks/folders/{f['id']}", headers=a, json={"name": "Renamed"}).json()[
            "name"
        ]
        == "Renamed"
    )
    assert client.delete(f"/tasks/folders/{f['id']}", headers=b).status_code == 404
    assert client.delete(f"/tasks/folders/{f['id']}", headers=a).status_code == 204
    assert client.get(f"/tasks/{task['id']}", headers=a).status_code == 200
    assert task["id"] in [t["id"] for t in client.get("/tasks?folder=unfiled", headers=a).json()]


def test_folder_cannot_grant_task_access(client):
    boss, a, b = leader(client), olesya(client), maya(client)
    p = corporate_project(client, boss)
    task = client.post(
        "/tasks",
        headers=boss,
        json={
            "project_id": p["id"],
            "title": "Private assigned task",
            "primary_assignee_id": user_id(client, a),
        },
    ).json()
    f = client.post("/tasks/folders", headers=b, json={"name": "Foreign"}).json()
    assert (
        client.patch(
            f"/tasks/{task['id']}/folder", headers=b, json={"folder_id": f["id"]}
        ).status_code
        == 404
    )
    assert client.post("/tasks/folders", headers=a, json={"name": "   "}).status_code == 422
    assert client.get("/tasks?folder=invalid", headers=a).status_code == 422


def test_telegram_and_project_collections(client):
    h = leader(client)
    uid = user_id(client, h)
    p = client.post("/projects", headers=h, json={"name": "Personal", "is_personal": True}).json()
    t = client.post(
        "/tasks",
        headers=h,
        json={
            "project_id": p["id"],
            "title": "Bot task",
            "primary_assignee_id": uid,
            "tags": ["telegram"],
        },
    ).json()
    assert t["id"] in [x["id"] for x in client.get("/tasks?folder=telegram", headers=h).json()]
    assert t["id"] not in [x["id"] for x in client.get("/tasks?folder=projects", headers=h).json()]
