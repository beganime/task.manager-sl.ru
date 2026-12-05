from datetime import date, timedelta

from tests.conftest import login_headers
from tests.helpers import leader, maya, user_id

ROOT = "/organizations/current"
LEDGER = ROOT + "/finance"
ROLES = ROOT + "/roles"


def entry(**changes):
    return dict(
        {
            "kind": "income",
            "amount": "200.35",
            "business_date": (date.today() - timedelta(days=1)).isoformat(),
            "category": "Продажи",
            "note": "Заказ 12",
            "request_key": "device-request-1",
        },
        **changes,
    )


def test_shared_ledger_and_optional_roles(client):
    admin, worker = leader(client), maya(client)
    member = f"{ROLES}/members/{user_id(client, worker)}"
    catalog = {r["name"]: r["id"] for r in client.get(ROLES, headers=admin).json()}
    assert len(catalog) == 4
    assert client.get(LEDGER, headers=admin).json()["balance"] == "0.00"
    assert client.get(LEDGER, headers=worker).status_code == 403
    assert client.post(ROLES, headers=worker, json={"name": "Кассир"}).status_code == 403
    role = client.post(ROLES, headers=admin, json={"name": "Кассир", "post_expense": True})
    assert role.status_code == 201
    ids = [catalog["Менеджеры по продажам"], role.json()["id"]]
    assert client.put(member, headers=admin, json={"role_ids": ids}).status_code == 200
    assert client.post(ROLES, headers=admin, json={"name": "кассир"}).status_code == 409
    assert client.post(LEDGER + "/entries", headers=admin, json=entry()).status_code == 201
    expense = entry(kind="expense", amount="0.36", category="Доставка")
    result = client.post(LEDGER + "/entries", headers=worker, json=expense)
    assert result.status_code == 201 and result.json()["amount"] == "0.36"
    assert (
        client.post(LEDGER + "/entries", headers=worker, json=expense).json()["id"]
        == result.json()["id"]
    )
    assert (
        client.post(
            LEDGER + "/entries", headers=worker, json={**expense, "amount": "30"}
        ).status_code
        == 409
    )
    personal = client.get(LEDGER, headers=worker).json()
    assert personal["balance"] is None and len(personal["entries"]) == 1
    shared = client.get(LEDGER, headers=admin).json()
    assert (shared["income"], shared["expense"], shared["balance"]) == ("200.35", "0.36", "199.99")
    assert len(shared["entries"]) == 2
    void = f"{LEDGER}/entries/{result.json()['id']}/void"
    assert client.post(void, headers=worker, json={"reason": "Дублирование"}).status_code == 403
    assert client.post(void, headers=admin, json={"reason": "Дублирование"}).status_code == 200
    assert (
        client.post(void, headers=admin, json={"reason": "Повтор"}).json()["void_reason"]
        == "Дублирование"
    )
    assert client.get(LEDGER, headers=admin).json()["balance"] == "200.35"
    for wrong in ("0", "-2", "12.001", "NaN"):
        assert (
            client.post(LEDGER + "/entries", headers=admin, json=entry(amount=wrong)).status_code
            == 422
        )
    client.put(member, headers=admin, json={"role_ids": [catalog["Бухгалтер"]]})
    assert client.get(LEDGER, headers=worker).json()["balance"] == "200.35"
    client.put(member, headers=admin, json={"role_ids": []})
    assert client.post(LEDGER + "/entries", headers=worker, json=expense).status_code == 403


def test_company_boundaries_and_new_company_without_staff_roles(client):
    admin = leader(client)
    other_id = client.post("/organizations", headers=admin, json={"name": "Новая компания"}).json()[
        "id"
    ]
    data = {
        "full_name": "Администратор",
        "email": "finance@example.com",
        "password": "DemoAccount123",
        "role": "admin",
        "organization_id": other_id,
    }
    assert client.post("/admin/users", headers=admin, json=data).status_code == 201
    other = login_headers(client, data["email"], data["password"])
    client.post(LEDGER + "/entries", headers=admin, json=entry())
    assert client.get(LEDGER, headers=other).json()["entries"] == []
    assert (
        client.post(LEDGER + "/entries", headers=other, json=entry(amount="3.04")).status_code
        == 201
    )
    assert client.get(LEDGER, headers=admin).json()["balance"] == "200.35"
    foreign = client.post(
        ROLES, headers=admin, json={"name": "Контролёр", "view_ledger": True}
    ).json()["id"]
    assert foreign not in [role["id"] for role in client.get(ROLES, headers=other).json()]
    assert (
        client.put(
            f"{ROLES}/members/{user_id(client, other)}", headers=other, json={"role_ids": [foreign]}
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"{ROLES}/members/{user_id(client, admin)}", headers=other, json={"role_ids": []}
        ).status_code
        == 404
    )


def test_ledger_pagination_and_concurrent_retry(client):
    from concurrent.futures import ThreadPoolExecutor

    admin = leader(client)
    path = LEDGER + "/entries"
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(lambda _: client.post(path, headers=admin, json=entry()), range(2))
        )
    assert [r.status_code for r in responses] == [201, 201]
    assert responses[0].json()["id"] == responses[1].json()["id"]
    for index in range(50):
        response = client.post(
            path, headers=admin, json=entry(request_key=f"small-payment-{index}", amount="0.01")
        )
        assert response.status_code == 201
    page = client.get(LEDGER, headers=admin).json()
    assert len(page["entries"]) == 50
    assert page["balance"] == "200.85"
    older = client.get(LEDGER, params={"before": page["next_before"]}, headers=admin).json()
    assert [r["id"] for r in older["entries"]] == [responses[0].json()["id"]]
    assert older["balance"] == page["balance"] and older["next_before"] is None
