import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "prefs") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Prefs Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_preferences_default_view_toggle_and_forget(client: TestClient) -> None:
    headers = _auth_headers(client)

    response = client.get("/api/v1/memory/preferences", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["enabled"] is True
    assert body["weights"] == {}
    assert body["signal_count"] == 0
    assert body["signals"] == []

    toggled = client.post(
        "/api/v1/memory/preferences/toggle", json={"enabled": False}, headers=headers
    )
    assert toggled.status_code == 200, toggled.text
    assert toggled.json()["enabled"] is False

    # The toggle is mirrored into the memory_learning consent record.
    consents = client.get("/api/v1/consents", headers=headers)
    assert consents.status_code == 200, consents.text
    assert any(
        c["scope"] == "memory_learning" and c["granted"] is False
        for c in consents.json()
    ), consents.text

    exported = client.get("/api/v1/memory/export", headers=headers)
    assert exported.status_code == 200, exported.text
    assert exported.json()["preferences"]["enabled"] is False

    reenabled = client.post(
        "/api/v1/memory/preferences/toggle", json={"enabled": True}, headers=headers
    )
    assert reenabled.json()["enabled"] is True

    assert client.delete("/api/v1/memory/preferences", headers=headers).status_code == 204
    after = client.get("/api/v1/memory/preferences", headers=headers).json()
    assert after["signal_count"] == 0
    assert after["weights"] == {}
    assert after["enabled"] is True


def test_preferences_are_per_user(client: TestClient) -> None:
    headers = _auth_headers(client)
    intruder = _auth_headers(client, "intruder")

    toggled = client.post(
        "/api/v1/memory/preferences/toggle", json={"enabled": False}, headers=headers
    )
    assert toggled.status_code == 200, toggled.text

    other_view = client.get("/api/v1/memory/preferences", headers=intruder)
    assert other_view.status_code == 200, other_view.text
    assert other_view.json()["enabled"] is True


def test_preferences_require_auth(client: TestClient) -> None:
    assert client.get("/api/v1/memory/preferences").status_code in (401, 403)
    assert (
        client.post("/api/v1/memory/preferences/toggle", json={"enabled": False}).status_code
        in (401, 403)
    )
