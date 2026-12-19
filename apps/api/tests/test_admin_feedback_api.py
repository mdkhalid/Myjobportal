import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "admfb") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "full_name": "Admin Feedback Tester",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_feedback_summary_requires_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/admin/feedback/summary").status_code == 401
    assert client.get("/api/v1/admin/feedback/summary?limit=5").status_code == 401


def test_admin_feedback_summary_forbidden_for_non_admin(client: TestClient) -> None:
    headers = _auth_headers(client)
    response = client.get("/api/v1/admin/feedback/summary", headers=headers)
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_admin_feedback_summary_limit_bounds(client: TestClient) -> None:
    headers = _auth_headers(client, prefix="admfb-limit")
    # Query validation runs before the admin check, so out-of-range limits are 422
    # for any authenticated caller.
    for limit in ("0", "51", "abc"):
        response = client.get(
            f"/api/v1/admin/feedback/summary?limit={limit}", headers=headers
        )
        assert response.status_code == 422, response.text
