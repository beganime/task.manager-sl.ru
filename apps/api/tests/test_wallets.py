from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from tests.conftest import login_headers
from tests.helpers import leader, maya, olesya, user_id

ROOT = "/organizations/current/wallet"
P = ROOT + "/payments"
LEDGER = "/organizations/current/finance"
DAY = (date.today() - timedelta(days=1)).isoformat()


def data(member, key="salary-first-001", kind="salary", amount="100.05"):
    return {
        "recipient_id": member,
        "request_key": key,
        "kind": kind,
        "amount": amount,
        "method": "cash",
        "pay_day": None if kind == "transfer" else DAY,
    }


def act(client, headers, row, action):
    return client.post(f"{P}/{row}/{action}", headers=headers)


def balance(client, headers):
    return client.get(ROOT, headers=headers).json()["balance"]


def test_payroll_dates_rights_receipt_and_dispute(client):
    boss, worker, peer = leader(client), maya(client), olesya(client)
    uid = user_id(client, worker)
    draft = data(uid)
    assert balance(client, worker) == "0.00"
    assert client.post(P, headers=worker, json=draft).status_code == 403
    created = client.post(P, headers=boss, json=draft)
    assert created.status_code == 201, created.text
    row = created.json()["id"]
    assert client.post(P, headers=boss, json=draft).json()["id"] == row
    assert client.post(P, headers=boss, json={**draft, "amount": "9"}).status_code == 409
    assert (
        client.post(P, headers=boss, json={**draft, "request_key": "different-key-01"}).status_code
        == 409
    )
    assert client.get(
        ROOT + "/calendar", params={"start": DAY, "end": DAY}, headers=worker
    ).json() == [{"day": DAY, "count": 1}]
    assert client.get(P, params={"day": DAY}, headers=peer).json()["items"] == []
    assert act(client, worker, row, "receive").status_code == 409
    assert act(client, boss, row, "issue").status_code == 200
    assert act(client, boss, row, "receive").status_code == 403
    assert act(client, peer, row, "dispute").status_code == 403
    assert client.get(ROOT, headers=worker).json()["pending"] == 1
    assert act(client, worker, row, "dispute").json()["status"] == "disputed"
    assert balance(client, worker) == "0.00"
    assert act(client, worker, row, "confirm_late").status_code == 200
    assert act(client, worker, row, "confirm_late").status_code == 200
    assert act(client, boss, row, "issue").status_code == 200
    assert balance(client, worker) == "100.05"
    journal = client.get(LEDGER, headers=boss).json()
    assert journal["expense"] == "100.05" and len(journal["entries"]) == 1
    entry = journal["entries"][0]["id"]
    assert (
        client.post(
            f"{LEDGER}/entries/{entry}/void", headers=boss, json={"reason": "Ошибка"}
        ).status_code
        == 409
    )
    row2 = client.post(P, headers=boss, json=data(uid, "bonus-refund-001", "bonus")).json()["id"]
    act(client, boss, row2, "issue")
    act(client, worker, row2, "dispute")
    for _ in range(2):
        assert act(client, boss, row2, "return").json()["status"] == "returned"
    assert client.get(LEDGER, headers=boss).json()["expense"] == "100.05"
    assert act(client, worker, row2, "confirm_late").status_code == 409


def test_concurrent_transfers_and_receipts(client):
    boss, worker, peer = leader(client), maya(client), olesya(client)
    uid, pid = user_id(client, worker), user_id(client, peer)
    row = client.post(P, headers=boss, json=data(uid)).json()["id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: act(client, boss, row, "issue").status_code, range(2))) == [
            200,
            200,
        ]
        assert list(
            pool.map(lambda _: act(client, worker, row, "receive").status_code, range(2))
        ) == [200, 200]
        req = data(pid, "transfer-same-01", "transfer", "60.01")
        results = list(pool.map(lambda _: client.post(P, headers=worker, json=req), range(2)))
    assert results[0].status_code == results[1].status_code == 201
    transfer = results[0].json()["id"]
    assert results[1].json()["id"] == transfer
    assert balance(client, worker) == "40.04" and balance(client, peer) == "0.00"
    assert (
        client.post(P, headers=worker, json={**req, "request_key": "transfer-next-02"}).status_code
        == 409
    )
    act(client, peer, transfer, "dispute")
    assert act(client, worker, transfer, "return").status_code == 200
    assert balance(client, worker) == "100.05"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda k: client.post(P, headers=worker, json={**req, "request_key": k}),
                ["independent-op-001", "independent-op-002"],
            )
        )
    assert sorted(r.status_code for r in results) == [201, 409]
    row = next(r.json()["id"] for r in results if r.status_code == 201)
    assert act(client, peer, row, "receive").status_code == 200
    assert balance(client, peer) == "60.01" and balance(client, worker) == "40.04"
    assert client.get(LEDGER, headers=boss).json()["expense"] == "100.05"


def test_accountant_and_tenant_scope(client):
    boss, worker, peer = leader(client), maya(client), olesya(client)
    uid, pid = user_id(client, worker), user_id(client, peer)
    roles = "/organizations/current/roles"
    accountant = next(
        r["id"] for r in client.get(roles, headers=boss).json() if r["name"] == "Бухгалтер"
    )
    assert (
        client.put(
            f"{roles}/members/{uid}", json={"role_ids": [accountant]}, headers=boss
        ).status_code
        == 200
    )
    future = (date.today() + timedelta(days=7)).isoformat()
    row = client.post(
        P, json={**data(pid, kind="overtime"), "pay_day": future, "method": "card"}, headers=worker
    ).json()["id"]
    assert act(client, worker, row, "issue").status_code == 409
    oid = client.post("/organizations", headers=boss, json={"name": "Другой офис"}).json()["id"]
    account = {
        "email": "payroll-other@example.com",
        "password": "DemoPassword123",
        "full_name": "Другой руководитель",
        "role": "admin",
        "organization_id": oid,
    }
    assert client.post("/admin/users", headers=boss, json=account).status_code == 201
    outside = login_headers(client, account["email"], account["password"])
    assert (
        client.get(
            ROOT + "/calendar", params={"start": future, "end": future}, headers=outside
        ).json()
        == []
    )
    assert client.post(P, headers=outside, json=data(pid)).status_code == 404
    assert act(client, outside, row, "cancel").status_code == 404
    assert act(client, worker, row, "cancel").status_code == 200
