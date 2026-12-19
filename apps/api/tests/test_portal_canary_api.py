import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "canary") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "full_name": "Canary Tester",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_canary_requires_authentication(client: TestClient) -> None:
    response = client.post(f"/api/v1/admin/portals/{uuid.uuid4()}/canary")
    assert response.status_code == 401, response.text


def test_admin_canary_forbidden_for_non_admin(client: TestClient) -> None:
    headers = _auth_headers(client)
    listed = client.get("/api/v1/portals", headers=headers)
    assert listed.status_code == 200, listed.text
    adapter_id = listed.json()[0]["id"]

    response = client.post(
        f"/api/v1/admin/portals/{adapter_id}/canary", headers=headers
    )
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN"
