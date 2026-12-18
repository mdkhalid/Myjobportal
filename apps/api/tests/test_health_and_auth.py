import logging
import uuid
from typing import Any

from fastapi.testclient import TestClient


def _unique_email(prefix: str = "test") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"


def _signup(client: TestClient, email: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "full_name": "Test User",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_healthz(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_readyz(client: TestClient) -> None:
    response = client.get("/readyz")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ready", "not_ready"}
    assert "database" in body


def test_request_id_header_and_structured_log(client: TestClient, caplog: Any) -> None:
    caplog.set_level(logging.INFO)
    logger = logging.getLogger("app.main")
    original_handlers = list(logger.handlers)
    original_filters = list(logger.filters)
    logger.handlers = [caplog.handler]
    logger.filters = []
    logger.propagate = False
    try:
        response = client.get("/healthz", headers={"X-Request-ID": "req-test-123"})
    finally:
        logger.handlers = original_handlers
        logger.filters = original_filters
        logger.propagate = True
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-test-123"

    record = next(r for r in caplog.records if r.message == "request_complete")
    assert getattr(record, "request_id", None) == "req-test-123"
    assert getattr(record, "status_code", None) == 200
    assert getattr(record, "path", None) == "/healthz"


def test_signup_login_and_me(client: TestClient) -> None:
    email = _unique_email()
    body = _signup(client, email)
    assert body["user"]["email"] == email
    assert body["access_token"]

    me = client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == email
    assert me.json()["profile"] is not None

    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "correct-horse-battery"},
    )
    assert login.status_code == 200


def test_refresh_rotation_and_logout(client: TestClient) -> None:
    email = _unique_email()
    _signup(client, email)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "correct-horse-battery"},
    )
    assert login.status_code == 200
    first_refresh = login.json()["refresh_token"]

    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert refreshed.status_code == 200
    second_refresh = refreshed.json()["refresh_token"]
    assert second_refresh != first_refresh

    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert reused.status_code == 401

    revoked = client.post("/api/v1/auth/refresh", json={"refresh_token": second_refresh})
    assert revoked.status_code == 401

    relogin = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "correct-horse-battery"},
    )
    assert relogin.status_code == 200
    logout = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": relogin.json()["refresh_token"]},
    )
    assert logout.status_code == 204


def test_profile_patch(client: TestClient) -> None:
    email = _unique_email()
    body = _signup(client, email)
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    response = client.patch(
        "/api/v1/users/me/profile",
        json={"desired_titles": ["Backend Engineer"], "remote_pref": "remote"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["desired_titles"] == ["Backend Engineer"]
    assert response.json()["remote_pref"] == "remote"


def test_forgot_password_is_always_accepted(client: TestClient) -> None:
    email = _unique_email()
    _signup(client, email)
    response = client.post("/api/v1/auth/password/forgot", json={"email": email})
    assert response.status_code == 202
    missing = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "missing@example.com"},
    )
    assert missing.status_code == 202
