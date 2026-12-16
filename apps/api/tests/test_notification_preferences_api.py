import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "notif") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Notif Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_notification_preferences_defaults_and_update(client: TestClient) -> None:
    headers = _auth_headers(client)

    res = client.get("/api/v1/notifications/preferences", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["digest_frequency"] == "off"
    assert body["quiet_hours_enabled"] is False
    assert body["quiet_hours_start"] == 22
    assert body["quiet_hours_end"] == 8
    assert body["quiet_hours_timezone"] == "UTC"
    assert body["email_unsubscribed"] is False
    assert "saved_search.match" in body["channels"]
    assert body["channels"]["saved_search.match"]["in_app"] is True
    assert body["channels"]["generation.completed"]["email"] is True

    updated = client.put(
        "/api/v1/notifications/preferences",
        headers=headers,
        json={
            "digest_frequency": "daily",
            "quiet_hours_enabled": True,
            "quiet_hours_start": 21,
            "quiet_hours_end": 7,
            "quiet_hours_timezone": "Asia/Kolkata",
            "channels": {
                "saved_search.match": {"in_app": False, "email": False},
                "generation.completed": {"in_app": True, "email": False},
            },
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["digest_frequency"] == "daily"
    assert body["quiet_hours_enabled"] is True
    assert body["quiet_hours_start"] == 21
    assert body["quiet_hours_end"] == 7
    assert body["quiet_hours_timezone"] == "Asia/Kolkata"
    assert body["channels"]["saved_search.match"]["in_app"] is False
    assert body["channels"]["generation.completed"]["email"] is False

    # Security type cannot be overridden.
    sec = client.put(
        "/api/v1/notifications/preferences",
        headers=headers,
        json={"channels": {"verify_email": {"in_app": True, "email": False}}},
    )
    assert sec.status_code == 200, sec.text
    body = sec.json()
    # security type is not exposed as a mutable stored channel; defaults remain enforced
    verify = body["channels"].get("verify_email")
    assert verify is None or verify.get("email") is not False


def test_notification_preferences_are_per_user(client: TestClient) -> None:
    headers = _auth_headers(client)
    intruder = _auth_headers(client, "intruder2")

    client.put(
        "/api/v1/notifications/preferences",
        headers=headers,
        json={"digest_frequency": "weekly"},
    )
    mine = client.get("/api/v1/notifications/preferences", headers=headers).json()
    theirs = client.get("/api/v1/notifications/preferences", headers=intruder).json()
    assert mine["digest_frequency"] == "weekly"
    assert theirs["digest_frequency"] == "off"


def test_unsubscribe_token_endpoint(client: TestClient) -> None:
    headers = _auth_headers(client)
    # Build a token via the service helper.
    from app.modules.notifications.service import _unsubscribe_token

    # Grab own user id from /users/me
    me = client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200, me.text
    user_id = me.json()["id"]
    token = _unsubscribe_token(user_id)

    res = client.get(f"/api/v1/notifications/unsubscribe?token={token}")
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "unsubscribed"

    prefs = client.get("/api/v1/notifications/preferences", headers=headers).json()
    assert prefs["email_unsubscribed"] is True

    bad = client.get("/api/v1/notifications/unsubscribe?token=bad.token")
    assert bad.status_code == 400
