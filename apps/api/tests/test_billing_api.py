import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


def _signup(client: TestClient, prefix: str) -> tuple[dict[str, str], str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "full_name": "Billing Tester",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, email, str(body["user"]["id"])


@pytest.fixture
def as_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bypass the service admin guard; the guard itself is tested separately."""
    monkeypatch.setattr("app.modules.billing.router.require_admin", lambda _user: None)
    monkeypatch.setattr("app.modules.billing.service.require_admin", lambda _user: None)


def _plan_payload(name: str, applications: int = 1, budget: float = 2.0) -> dict:
    return {
        "name": name,
        "description": "Test plan",
        "price_monthly": 9.0,
        "features": ["priority"],
        "quota_monthly_applications": applications,
        "quota_monthly_generations": 5,
        "quota_monthly_budget_usd": budget,
        "trial_allowed": True,
        "trial_period_days": 7,
        "sort_order": 1,
    }


def test_billing_endpoints_require_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/billing/plans").status_code == 401
    assert client.get("/api/v1/billing/me/quota").status_code == 401
    assert client.get("/api/v1/admin/billing/invoices").status_code == 401
    # Webhook fails closed when no secret is configured (503), before body auth.
    assert client.post("/api/v1/billing/webhooks", json={}).status_code == 503


def test_billing_admin_endpoints_forbid_non_admin(client: TestClient) -> None:
    headers, _, _ = _signup(client, "bill-nonadmin")
    assert (
        client.post(
            "/api/v1/admin/billing/plans", json=_plan_payload("x"), headers=headers
        ).status_code
        == 403
    )
    assert client.get("/api/v1/admin/billing/invoices", headers=headers).status_code == 403


def test_plan_crud_subscription_and_hard_cap(
    client: TestClient, as_admin: None
) -> None:
    admin_headers, _, _ = _signup(client, "bill-admin")
    name = f"pro-{uuid.uuid4().hex[:8]}"
    created = client.post(
        "/api/v1/admin/billing/plans", json=_plan_payload(name), headers=admin_headers
    )
    assert created.status_code == 201, created.text
    plan = created.json()
    assert plan["quota_monthly_applications"] == 1
    assert plan["price_monthly"] == 9.0

    assert client.get("/api/v1/billing/plans", headers=admin_headers).status_code == 200
    got = client.get(f"/api/v1/billing/plans/{plan['id']}", headers=admin_headers)
    assert got.status_code == 200 and got.json()["name"] == name

    patched = client.put(
        f"/api/v1/admin/billing/plans/{plan['id']}",
        json={"price_monthly": 12.0},
        headers=admin_headers,
    )
    assert patched.status_code == 200 and patched.json()["price_monthly"] == 12.0

    user_headers, _, user_id = _signup(client, "bill-user")
    assigned = client.post(
        f"/api/v1/admin/billing/users/{user_id}/subscription",
        json={"plan_id": plan["id"], "status": "trial"},
        headers=admin_headers,
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["plan_name"] == name

    quota = client.get("/api/v1/billing/me/quota", headers=user_headers)
    assert quota.status_code == 200, quota.text
    assert quota.json()["quota_monthly_applications"] == 1
    assert quota.json()["trial_remaining_days"] >= 6

    check = client.post("/api/v1/billing/me/check-limit", headers=user_headers)
    assert check.status_code == 200 and check.json()["can_apply"] is True

    recorded = client.post(
        "/api/v1/billing/me/applications",
        json={"cost_usd": 1.0, "applications": 1},
        headers=user_headers,
    )
    assert recorded.status_code == 200, recorded.text
    assert recorded.json()["applications_used"] == 1

    check = client.post("/api/v1/billing/me/check-limit", headers=user_headers)
    assert check.json()["can_apply"] is False
    assert check.json()["reason"] == "APPLICATION_LIMIT_EXCEEDED"


def test_invoices_and_webhook_idempotency(
    client: TestClient, as_admin: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin_headers, _, _ = _signup(client, "bill-inv-admin")
    user_headers, _, user_id = _signup(client, "bill-inv-user")

    plans = client.get("/api/v1/billing/plans", headers=user_headers).json()
    assert plans, "a plan must exist to invoice against"
    plan_id = plans[0]["id"]

    created = client.post(
        "/api/v1/admin/billing/invoices",
        json={
            "user_id": user_id,
            "plan_id": plan_id,
            "period_start": "2026-12-01T00:00:00Z",
            "period_end": "2027-01-01T00:00:00Z",
            "amount": 9.0,
            "external_id": f"inv-{uuid.uuid4().hex[:8]}",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    invoice = created.json()
    assert invoice["status"] == "pending"

    mine = client.get("/api/v1/billing/me/invoices", headers=user_headers)
    assert mine.status_code == 200 and any(i["id"] == invoice["id"] for i in mine.json())

    payload = {
        "event": "invoice.paid",
        "data": {"invoice_id": invoice["id"], "status": "paid"},
        "external_id": f"evt-{uuid.uuid4().hex[:8]}",
    }
    assert client.post("/api/v1/billing/webhooks", json=payload).status_code == 503

    monkeypatch.setattr(
        "app.modules.billing.router.get_settings",
        lambda: SimpleNamespace(billing_webhook_secret="test-webhook-secret"),
    )
    assert (
        client.post(
            "/api/v1/billing/webhooks", json=payload, headers={"X-Billing-Secret": "wrong"}
        ).status_code
        == 401
    )

    headers = {"X-Billing-Secret": "test-webhook-secret"}
    first = client.post("/api/v1/billing/webhooks", json=payload, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "processed"

    # Redelivery is idempotent: same event id returns the original result.
    again = client.post("/api/v1/billing/webhooks", json=payload, headers=headers)
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]

    paid = client.get(f"/api/v1/billing/me/invoices/{invoice['id']}", headers=user_headers)
    assert paid.status_code == 200 and paid.json()["status"] == "paid"
    assert paid.json()["paid_at"] is not None
