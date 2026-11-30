from fastapi.testclient import TestClient

from tests.helpers import olesya


def test_push_token_lifecycle(client: TestClient) -> None:
    headers = olesya(client)
    payload = {
        "token": "ExponentPushToken[test-device-token-123456]",
        "platform": "android",
        "device_name": "Test phone",
    }
    created = client.post("/devices/push-token", headers=headers, json=payload)
    assert created.status_code == 200, created.text
    assert created.json()["platform"] == "android"

    repeated = client.post("/devices/push-token", headers=headers, json=payload)
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["id"] == created.json()["id"]

    removed = client.request("DELETE", "/devices/push-token", headers=headers, json=payload)
    assert removed.status_code == 204


def test_push_token_validation(client: TestClient) -> None:
    response = client.post(
        "/devices/push-token",
        headers=olesya(client),
        json={"token": "not-a-token", "platform": "web"},
    )
    assert response.status_code == 422
