import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "flags") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "full_name": "Feature Flag Tester",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_flags_require_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/admin/flags").status_code == 401
    assert (
        client.patch(
            "/api/v1/admin/flags/auto_apply", json={"enabled": True}
        ).status_code
        == 401
    )


def test_admin_flags_forbidden_for_non_admin(client: TestClient) -> None:
    headers = _auth_headers(client)
    for response in (
        client.get("/api/v1/admin/flags", headers=headers),
        client.get("/api/v1/admin/flags?environment=staging", headers=headers),
        client.patch(
            "/api/v1/admin/flags/auto_apply",
            json={"enabled": True, "environment": "staging"},
            headers=headers,
        ),
    ):
        assert response.status_code == 403, response.text
        assert response.json()["error"]["code"] == "FORBIDDEN", response.text


def test_admin_flags_validation(client: TestClient) -> None:
    headers = _auth_headers(client, prefix="flags-val")
    # Schema-level query validation runs before authentication/authorization.
    assert (
        client.get(
            "/api/v1/admin/flags?environment=" + "x" * 40, headers=headers
        ).status_code
        == 422
    )
    # Semantic label/body validation happens in the admin-only service layer,
    # so non-admins receive 403 regardless of label/body shape.
    malformed = client.get(
        "/api/v1/admin/flags?environment=BAD%20ENV", headers=headers
    )
    assert malformed.status_code == 403, malformed.text
    assert malformed.json()["error"]["code"] == "FORBIDDEN"
    # Body schema validation also runs before the admin gate, except values
    # Pydantic can coerce (e.g. "yes" -> True), which reach the 403 gate.
    for payload in (
        {"enabled": "maybe"},
        {"enabled": True, "extra": 1},
        {},
    ):
        response = client.patch(
            "/api/v1/admin/flags/auto_apply", json=payload, headers=headers
        )
        assert response.status_code == 422, response.text
    coerced = client.patch(
        "/api/v1/admin/flags/auto_apply",
        json={"enabled": "yes"},
        headers=headers,
    )
    assert coerced.status_code == 403, coerced.text
    assert coerced.json()["error"]["code"] == "FORBIDDEN"
