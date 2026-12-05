from tests.helpers import leader, olesya
from tests.conftest import login_headers


def test_agent_sale_company_and_employee(client):
    owner = leader(client)
    worker = olesya(client)
    data = {"company": "Example Company", "email": "buyer@example.com", "contact": "Company Admin", "seats": 150}
    order = client.post("/public/purchases", json=data)
    assert order.status_code == 201
    activate = f"/admin/purchases/{order.json()['id']}/activate"
    payment = {"contract": "A-123", "admin_email": data["email"], "password": "ExampleDemo123"}
    assert client.get("/admin/purchases", headers=worker).status_code == 403
    assert client.post(activate, json=payment, headers=worker).status_code == 403
    opened = client.post(activate, json=payment, headers=owner)
    assert opened.status_code == 200, opened.text
    assert client.post(activate, json=payment, headers=owner).json() == opened.json()
    admin = login_headers(client, data["email"], payment["password"])
    assert client.get("/projects", headers=admin).json() == []
    me = client.get("/auth/me", headers=admin).json()
    assert me["role"] == "admin" and not me["is_superadmin"]
    employee = {"email": "employee@example.com", "password": "ExampleDemo234", "full_name": "Employee One", "manager_id": me["id"], "role": "manager"}
    assert client.post("/admin/users", headers=admin, json=employee).status_code == 201
    assert {u["email"] for u in client.get("/admin/users", headers=admin).json()} == {employee["email"], data["email"]}
    assert client.get("/admin/purchases", headers=admin).status_code == 403
    assert client.post("/admin/users", headers=owner, json={**employee,"role":"superadmin"}).status_code == 403


def test_sale_seat_limit_and_atomic_activation(client):
    from tests import conftest
    import asyncio
    from app.models import Organization
    owner = leader(client)
    data = {"company": "Seat Limit Demo", "email": "seats@example.com", "contact": "Team Admin", "seats": 150}
    request_id = client.post("/public/purchases", json=data).json()["id"]
    path = f"/admin/purchases/{request_id}/activate"
    payment = {"contract": "S-2", "admin_email": "olesya@elite-task.ru", "password": "SecureDemo234"}
    assert client.post(path, headers=owner, json=payment).status_code == 409
    assert not any(row["name"] == data["company"] for row in client.get("/organizations", headers=owner).json())
    payment["admin_email"] = data["email"]
    org_id = client.post(path, headers=owner, json=payment).json()["organization_id"]
    async def single_seat():
        async with conftest.session_factory() as session:
            org = await session.get(Organization, org_id)
            org.seat_limit = 1
            await session.commit()
    asyncio.run(single_seat())
    admin = login_headers(client, data["email"], payment["password"])
    manager = client.get("/auth/me", headers=admin).json()["id"]
    assert client.post("/admin/users", headers=admin, json={"full_name":"Extra seat", "email":"extra@example.com","password":"Example12345","manager_id":manager}).status_code == 409
