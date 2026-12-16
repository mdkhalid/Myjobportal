import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "admudit") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "full_name": "Admin Audit Tester",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_audit_endpoints_require_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/admin/consents").status_code == 401
    assert client.get("/api/v1/admin/audit-logs").status_code == 401
    assert client.get("/api/v1/admin/agent/runs").status_code == 401
    assert client.get(f"/api/v1/admin/agent/runs/{uuid.uuid4()}").status_code == 401
    assert client.get("/api/v1/admin/batches").status_code == 401
    assert client.get(f"/api/v1/admin/batches/{uuid.uuid4()}").status_code == 401
    assert client.get("/api/v1/admin/break-glass").status_code == 401
    assert (
        client.post(
            "/api/v1/admin/break-glass",
            json={"user_id": str(uuid.uuid4()), "reason": "support investigation request"},
        ).status_code
        == 401
    )
    assert (
        client.post(f"/api/v1/admin/break-glass/{uuid.uuid4()}/revoke").status_code == 401
    )
    assert client.get(f"/api/v1/admin/users/{uuid.uuid4()}/memory").status_code == 401


def test_admin_audit_endpoints_forbidden_for_non_admin(client: TestClient) -> None:
    headers = _auth_headers(client)
    user_id = str(uuid.uuid4())

    for response in (
        client.get("/api/v1/admin/consents", headers=headers),
        client.get("/api/v1/admin/audit-logs", headers=headers),
        client.get("/api/v1/admin/agent/runs", headers=headers),
        client.get(f"/api/v1/admin/agent/runs/{uuid.uuid4()}", headers=headers),
        client.get("/api/v1/admin/batches", headers=headers),
        client.get(f"/api/v1/admin/batches/{uuid.uuid4()}", headers=headers),
        client.get("/api/v1/admin/break-glass", headers=headers),
        client.post(
            "/api/v1/admin/break-glass",
            json={"user_id": user_id, "reason": "support investigation request"},
            headers=headers,
        ),
        client.post(f"/api/v1/admin/break-glass/{uuid.uuid4()}/revoke", headers=headers),
        client.get(f"/api/v1/admin/users/{user_id}/memory", headers=headers),
    ):
        assert response.status_code == 403, response.text
        assert response.json()["error"]["code"] == "FORBIDDEN", response.text
