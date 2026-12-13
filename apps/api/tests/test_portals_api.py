import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "portal") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Portal Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _greenhouse(client: TestClient, headers: dict[str, str]) -> dict:
    listed = client.get("/api/v1/portals", headers=headers)
    assert listed.status_code == 200, listed.text
    items = listed.json()
    assert items, "expected seeded portal adapters"
    return next(p for p in items if p["domain"] == "greenhouse.io")


def test_portal_connect_requires_consent_then_revokes(client: TestClient) -> None:
    headers = _auth_headers(client)
    greenhouse = _greenhouse(client, headers)
    adapter_id = greenhouse["id"]
    assert greenhouse["account"]["status"] == "not_connected"

    refused = client.post(f"/api/v1/portals/{adapter_id}/connect", json={}, headers=headers)
    assert refused.status_code == 409, refused.text
    assert refused.json()["error"]["code"] == "CONSENT_REQUIRED"

    consent = client.post(
        "/api/v1/consents",
        json={"scope": "portal_account", "adapter_id": adapter_id, "version": "2026-01"},
        headers=headers,
    )
    assert consent.status_code == 201, consent.text
    assert consent.json()["granted"] is True

    connected = client.post(f"/api/v1/portals/{adapter_id}/connect", json={}, headers=headers)
    assert connected.status_code == 202, connected.text
    assert connected.json()["status"] == "needs_login"
    assert connected.json()["live_view_url"] is None

    accounts = client.get("/api/v1/portals/accounts", headers=headers)
    assert accounts.status_code == 200, accounts.text
    assert [a["adapter_id"] for a in accounts.json()] == [adapter_id]
    assert accounts.json()[0]["status"] == "needs_login"

    current = _greenhouse(client, headers)
    assert current["account"]["status"] == "needs_login"

    assert client.delete(f"/api/v1/portals/{adapter_id}", headers=headers).status_code == 204
    revoked = _greenhouse(client, headers)
    assert revoked["account"]["status"] == "revoked"

    consents = client.get("/api/v1/consents", headers=headers)
    latest = next(c for c in consents.json() if c["scope"] == "portal_account")
    assert latest["granted"] is False


def test_portal_connect_with_consent_version_records_it(client: TestClient) -> None:
    headers = _auth_headers(client)
    greenhouse = _greenhouse(client, headers)
    connected = client.post(
        f"/api/v1/portals/{greenhouse['id']}/connect",
        json={"consent_version": "2026-02"},
        headers=headers,
    )
    assert connected.status_code == 202, connected.text
    consents = client.get("/api/v1/consents", headers=headers).json()
    assert any(c["version"] == "2026-02" and c["granted"] for c in consents)


def test_admin_endpoints_reject_non_admin(client: TestClient) -> None:
    headers = _auth_headers(client)
    greenhouse = _greenhouse(client, headers)
    listed = client.get("/api/v1/admin/portals", headers=headers)
    assert listed.status_code == 403, listed.text
    patched = client.patch(
        f"/api/v1/admin/portals/{greenhouse['id']}",
        json={"status": "disabled"},
        headers=headers,
    )
    assert patched.status_code == 403, patched.text


def test_invalid_consent_scope_rejected(client: TestClient) -> None:
    headers = _auth_headers(client)
    response = client.post(
        "/api/v1/consents", json={"scope": "nope", "version": "1"}, headers=headers
    )
    assert response.status_code == 422, response.text
