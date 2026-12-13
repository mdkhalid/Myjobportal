from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_healthz() -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_readyz() -> None:
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_signup_login_and_me() -> None:
    signup = client.post(
        "/api/v1/auth/signup",
        json={
            "email": "test@example.com",
            "password": "correct-horse-battery",
            "full_name": "Test User",
        },
    )
    assert signup.status_code == 201
    body = signup.json()
    assert body["user"]["email"] == "test@example.com"
    assert body["access_token"]

    me = client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "test@example.com"

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "correct-horse-battery"},
    )
    assert login.status_code == 200


def test_refresh_rotation_and_logout() -> None:
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "correct-horse-battery"},
    )
    assert login.status_code == 200
    first_refresh = login.json()["refresh_token"]

    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert refreshed.status_code == 200
    second_refresh = refreshed.json()["refresh_token"]
    assert second_refresh != first_refresh

    # Reusing the rotated token revokes the family.
    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert reused.status_code == 401

    revoked = client.post("/api/v1/auth/refresh", json={"refresh_token": second_refresh})
    assert revoked.status_code == 401

    relogin = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "correct-horse-battery"},
    )
    assert relogin.status_code == 200
    logout = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": relogin.json()["refresh_token"]},
    )
    assert logout.status_code == 204
