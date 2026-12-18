import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "admsrc") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "full_name": "Admin Source Tester",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_sources_require_authentication(client: TestClient) -> None:
    source_id = str(uuid.uuid4())
    assert client.get("/api/v1/admin/sources").status_code == 401
    assert (
        client.post("/api/v1/admin/sources", json={"name": "new-source"}).status_code == 401
    )
    assert client.get(f"/api/v1/admin/sources/{source_id}").status_code == 401
    assert (
        client.patch(f"/api/v1/admin/sources/{source_id}", json={"enabled": False}).status_code
        == 401
    )
    assert client.delete(f"/api/v1/admin/sources/{source_id}").status_code == 401
    assert client.post(f"/api/v1/admin/sources/{source_id}/sync").status_code == 401


def test_admin_sources_forbidden_for_non_admin(client: TestClient) -> None:
    headers = _auth_headers(client)
    source_id = str(uuid.uuid4())

    for response in (
        client.get("/api/v1/admin/sources", headers=headers),
        client.post("/api/v1/admin/sources", json={"name": "new-source"}, headers=headers),
        client.get(f"/api/v1/admin/sources/{source_id}", headers=headers),
        client.patch(
            f"/api/v1/admin/sources/{source_id}", json={"enabled": False}, headers=headers
        ),
        client.delete(f"/api/v1/admin/sources/{source_id}", headers=headers),
        client.post(f"/api/v1/admin/sources/{source_id}/sync", headers=headers),
    ):
        assert response.status_code == 403, response.text
        assert response.json()["error"]["code"] == "FORBIDDEN", response.text
