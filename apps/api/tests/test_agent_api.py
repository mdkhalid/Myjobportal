import uuid

from fastapi.testclient import TestClient

from tests.test_resumes import _pdf_bytes


def _auth_headers(client: TestClient, prefix: str = "agent") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Agent Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _upload_resume(client: TestClient, headers: dict[str, str]) -> None:
    response = client.post(
        "/api/v1/resumes",
        files={"file": ("cv.pdf", _pdf_bytes(), "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 202, response.text


def _set_profile(client: TestClient, headers: dict[str, str]) -> None:
    response = client.patch(
        "/api/v1/users/me/profile",
        json={"country": "IN", "remote_pref": "hybrid", "years_experience": 5},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def test_agent_match_run_audit_trail(client: TestClient) -> None:
    headers = _auth_headers(client)
    _upload_resume(client, headers)
    _set_profile(client, headers)

    created = client.post("/api/v1/agent/match-runs", json={}, headers=headers)
    assert created.status_code == 201, created.text
    run = created.json()
    assert run["kind"] == "match"
    assert run["status"] == "succeeded"
    assert run["steps"] <= 8
    tools = [step["tool"] for step in run["step_records"]]
    assert tools[0] == "plan"
    assert "save_matches" in tools
    assert all(step["input_hash"] for step in run["step_records"])

    fetched = client.get(f"/api/v1/agent/match-runs/{run['id']}", headers=headers)
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["id"] == run["id"]

    listed = client.get("/api/v1/agent/match-runs", headers=headers)
    assert listed.status_code == 200, listed.text
    assert any(item["id"] == run["id"] for item in listed.json())


def test_agent_run_cross_user_is_404(client: TestClient) -> None:
    headers = _auth_headers(client)
    intruder = _auth_headers(client, "intruder")
    _upload_resume(client, headers)
    created = client.post("/api/v1/agent/match-runs", json={}, headers=headers)
    assert created.status_code == 201, created.text

    fetched = client.get(f"/api/v1/agent/match-runs/{created.json()['id']}", headers=intruder)
    assert fetched.status_code == 404, fetched.text
    assert client.get("/api/v1/agent/match-runs", headers=intruder).json() == []


def test_agent_run_without_resume_records_failed_run(client: TestClient) -> None:
    headers = _auth_headers(client)
    response = client.post("/api/v1/agent/match-runs", json={}, headers=headers)
    assert response.status_code == 422, response.text

    listed = client.get("/api/v1/agent/match-runs", headers=headers)
    assert listed.json()[0]["status"] == "failed"


def test_skill_gaps_endpoint(client: TestClient) -> None:
    headers = _auth_headers(client)
    _upload_resume(client, headers)
    _set_profile(client, headers)
    created = client.post("/api/v1/agent/match-runs", json={}, headers=headers)
    assert created.status_code == 201, created.text

    gaps = client.get("/api/v1/matches/skill-gaps", headers=headers)
    assert gaps.status_code == 200, gaps.text
    body = gaps.json()
    assert body["matches_considered"] >= 0
    assert all(item["count"] >= 1 for item in body["items"])
