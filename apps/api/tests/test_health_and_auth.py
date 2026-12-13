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
