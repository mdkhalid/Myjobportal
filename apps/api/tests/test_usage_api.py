import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "usage") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Usage Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_usage_me_reports_period_totals_and_quotas(client: TestClient) -> None:
    headers = _auth_headers(client)
    response = client.get("/api/v1/usage/me", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()

    assert set(body.keys()) >= {"period", "totals", "quotas", "daily", "notes"}
    assert body["period"]["month"]
    assert body["period"]["reset_at"]

    totals = body["totals"]
    assert totals["generations"] == 0
    assert totals["applications"] == 0
    assert totals["cost_usd"] == 0.0

    quotas = body["quotas"]
    for key in (
        "monthly_generation_limit",
        "monthly_application_limit",
        "daily_batch_limit",
    ):
        metric = quotas[key]
        assert metric["used"] == 0
        assert metric["limit"] is not None and metric["limit"] > 0
        assert metric["remaining"] == metric["limit"]
        assert metric["percent"] == 0.0
        assert metric["exceeded"] is False
        assert metric["reset_at"]

    assert quotas["monthly_generation_limit"]["limit"] == 200
    assert quotas["monthly_application_limit"]["limit"] == 300
    assert quotas["daily_batch_limit"]["limit"] == 50

    assert isinstance(body["daily"], list)
    assert len(body["daily"]) == 14


def test_usage_me_requires_authentication(client: TestClient) -> None:
    response = client.get("/api/v1/usage/me")
    assert response.status_code == 401


def test_admin_usage_and_override_rejected_for_non_admin(client: TestClient) -> None:
    headers = _auth_headers(client)

    usage = client.get("/api/v1/admin/llm/usage", headers=headers)
    assert usage.status_code == 403, usage.text
    assert usage.json()["error"]["code"] == "FORBIDDEN"

    override = client.post(
        f"/api/v1/admin/users/{uuid.uuid4()}/quota",
        json={"overrides": {"monthly_generation_limit": 10}},
        headers=headers,
    )
    assert override.status_code == 403, override.text
    assert override.json()["error"]["code"] == "FORBIDDEN"
