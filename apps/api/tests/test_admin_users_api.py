import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "admusers") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Lookup Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_user_lookup_requires_admin(client: TestClient) -> None:
    headers = _auth_headers(client)
    assert client.get("/api/v1/admin/users").status_code == 401
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/admin/users/{uuid.uuid4()}",
            json={"status": "active"},
            headers=headers,
        ).status_code
        == 403
    )
