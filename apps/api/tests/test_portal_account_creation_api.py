import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings


def _auth_headers(client: TestClient, prefix: str = "acctcreate") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Creator"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _portal(client: TestClient, headers: dict[str, str], domain: str) -> dict:
    listed = client.get("/api/v1/portals", headers=headers)
    assert listed.status_code == 200, listed.text
    return next(item for item in listed.json() if item["domain"] == domain)


@pytest.fixture
def account_creation_enabled(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("FEATURE_ACCOUNT_CREATION", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_account_creation_gates_and_credential_rejection(client: TestClient) -> None:
    headers = _auth_headers(client)
    ashby = _portal(client, headers, "ashbyhq.com")
    greenhouse = _portal(client, headers, "greenhouse.io")

    # Adapter must declare create_account capability.
    unsupported = client.post(
        f"/api/v1/portals/{greenhouse['id']}/connect",
        json={"mode": "create", "consent_version": "2026-01"},
        headers=headers,
    )
    assert unsupported.status_code == 409, unsupported.text
    assert unsupported.json()["error"]["code"] == "ACCOUNT_CREATION_UNSUPPORTED"

    # Feature flag defaults off; creation fails closed even with capability.
    disabled = client.post(
        f"/api/v1/portals/{ashby['id']}/connect",
        json={"mode": "create", "consent_version": "2026-01"},
        headers=headers,
    )
    assert disabled.status_code == 409, disabled.text
    assert disabled.json()["error"]["code"] == "ACCOUNT_CREATION_DISABLED"

    # Credentials/OTP/terms acceptance are not accepted by the API shape at all.
    for extra in (
        {"password": "hunter2"},
        {"otp": "123456"},
        {"credentials": {}},
        {"terms_accepted": True},
    ):
        rejected = client.post(
            f"/api/v1/portals/{ashby['id']}/connect",
            json={"mode": "create", **extra},
            headers=headers,
        )
        assert rejected.status_code == 422, rejected.text


def test_account_creation_requires_distinct_consent_and_revokes(
    client: TestClient, account_creation_enabled: None
) -> None:
    headers = _auth_headers(client)
    ashby = _portal(client, headers, "ashbyhq.com")
    assert ashby["account_creation_enabled"] is True
    assert ashby["account_creation_consent"] is False

    # portal_account consent alone is not enough for create mode.
    portal_consent = client.post(
        "/api/v1/consents",
        json={"scope": "portal_account", "adapter_id": ashby["id"], "version": "2026-01"},
        headers=headers,
    )
    assert portal_consent.status_code == 201, portal_consent.text
    missing = client.post(
        f"/api/v1/portals/{ashby['id']}/connect",
        json={"mode": "create"},
        headers=headers,
    )
    assert missing.status_code == 409, missing.text
    assert missing.json()["error"]["code"] == "ACCOUNT_CREATION_CONSENT_REQUIRED"

    create_consent = client.post(
        "/api/v1/consents",
        json={
            "scope": "auto_create_accounts",
            "adapter_id": ashby["id"],
            "version": "2026-01",
        },
        headers=headers,
    )
    assert create_consent.status_code == 201, create_consent.text
    assert create_consent.json()["granted"] is True

    after_consent = _portal(client, headers, "ashbyhq.com")
    assert after_consent["account_creation_consent"] is True

    created = client.post(
        f"/api/v1/portals/{ashby['id']}/connect",
        json={"mode": "create", "login_identifier": "new-user@example.com"},
        headers=headers,
    )
    assert created.status_code == 202, created.text
    body = created.json()
    assert body["status"] == "pending_verification"
    assert body["verification_required"] is True
    assert body["handoff_reason"] == "email_or_otp_verification"
    assert body["live_view_url"] is None

    accounts = client.get("/api/v1/portals/accounts", headers=headers)
    assert accounts.status_code == 200, accounts.text
    assert accounts.json()[0]["status"] == "pending_verification"
    assert accounts.json()[0]["login_identifier"] == "new-user@example.com"

    updated = _portal(client, headers, "ashbyhq.com")
    assert updated["account"]["status"] == "pending_verification"

    revoked = client.delete(f"/api/v1/portals/{ashby['id']}", headers=headers)
    assert revoked.status_code == 204, revoked.text
    consents = client.get("/api/v1/consents", headers=headers).json()
    latest_create_consent = next(c for c in consents if c["scope"] == "auto_create_accounts")
    assert latest_create_consent["granted"] is False
    revoked_portal = _portal(client, headers, "ashbyhq.com")
    assert revoked_portal["account"]["status"] == "revoked"
    assert revoked_portal["account_creation_consent"] is False

    # Consent was revoked along with the account, so creation needs fresh consent.
    again = client.post(
        f"/api/v1/portals/{ashby['id']}/connect",
        json={"mode": "create"},
        headers=headers,
    )
    assert again.status_code == 409, again.text
    assert again.json()["error"]["code"] == "ACCOUNT_CREATION_CONSENT_REQUIRED"


def test_account_creation_records_both_consent_versions(
    client: TestClient, account_creation_enabled: None
) -> None:
    headers = _auth_headers(client)
    ashby = _portal(client, headers, "ashbyhq.com")

    created = client.post(
        f"/api/v1/portals/{ashby['id']}/connect",
        json={
            "mode": "create",
            "consent_version": "portal-2026-02",
            "account_creation_consent_version": "create-2026-02",
        },
        headers=headers,
    )
    assert created.status_code == 202, created.text

    consents = client.get("/api/v1/consents", headers=headers).json()
    portal_consent = next(c for c in consents if c["scope"] == "portal_account")
    create_consent = next(c for c in consents if c["scope"] == "auto_create_accounts")
    assert portal_consent["version"] == "portal-2026-02"
    assert portal_consent["granted"] is True
    assert create_consent["version"] == "create-2026-02"
    assert create_consent["granted"] is True

    # Admin consent history accepts the new scope filter.
    # (Non-admin still rejected by the admin route.)
    denied = client.get(
        "/api/v1/admin/consents?scope=auto_create_accounts", headers=headers
    )
    assert denied.status_code == 403, denied.text
