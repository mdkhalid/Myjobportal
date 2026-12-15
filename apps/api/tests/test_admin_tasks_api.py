import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "admintask") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "full_name": "Admin Task Tester",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_tasks_require_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/admin/tasks").status_code == 401
    assert client.get(f"/api/v1/admin/tasks/{uuid.uuid4()}").status_code == 401
    assert client.post(f"/api/v1/admin/tasks/{uuid.uuid4()}/replay").status_code == 401


def test_admin_tasks_forbidden_for_non_admin(client: TestClient) -> None:
    headers = _auth_headers(client)
    task_id = str(uuid.uuid4())

    listed = client.get("/api/v1/admin/tasks", headers=headers)
    assert listed.status_code == 403, listed.text
    assert listed.json()["error"]["code"] == "FORBIDDEN"

    detail = client.get(f"/api/v1/admin/tasks/{task_id}", headers=headers)
    assert detail.status_code == 403, detail.text

    replay = client.post(f"/api/v1/admin/tasks/{task_id}/replay", headers=headers)
    assert replay.status_code == 403, replay.text
