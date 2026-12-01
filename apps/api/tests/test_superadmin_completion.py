import asyncio

import pytest

from app.enums import UserRole
from app.models import User
from tests import conftest
from tests.helpers import corporate_project, leader, maya, olesya, user_id


@pytest.mark.parametrize(
    "role,flag", [(UserRole.CHIEF_MANAGER, True), (UserRole.SUPERADMIN, False)]
)
def test_superadmin_can_complete_other_authors_task_without_widening_visibility(client, role, flag):
    boss, worker, other = leader(client), olesya(client), maya(client)
    project = corporate_project(client, boss)
    task = client.post(
        "/tasks",
        headers=boss,
        json={
            "project_id": project["id"],
            "title": "Admin completion",
            "primary_assignee_id": user_id(client, other),
        },
    ).json()
    uid = user_id(client, worker)
    creator_id = user_id(client, boss)

    async def grant():
        async with conftest.session_factory() as session:
            creator = await session.get(User, creator_id)
            creator.is_superadmin = False  # Ordinary leader; platform authors are author-only.
            user = await session.get(User, uid)
            user.role = role
            user.is_superadmin = flag
            await session.commit()

    asyncio.run(grant())
    response = client.patch(f"/tasks/{task['id']}", headers=worker, json={"status": "done"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "done"
    private = client.post(
        "/projects", headers=boss, json={"name": "Private", "is_personal": True}
    ).json()
    hidden = client.post(
        "/tasks",
        headers=boss,
        json={
            "project_id": private["id"],
            "title": "Private task",
            "primary_assignee_id": user_id(client, boss),
        },
    ).json()
    assert (
        client.patch(f"/tasks/{hidden['id']}", headers=worker, json={"status": "done"}).status_code
        == 404
    )
    client.patch(f"/projects/{project['id']}", headers=boss, json={"is_archived": True})
    assert (
        client.patch(f"/tasks/{task['id']}", headers=worker, json={"status": "done"}).status_code
        == 409
    )
