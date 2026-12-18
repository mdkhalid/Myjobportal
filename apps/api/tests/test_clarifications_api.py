import uuid

from fastapi.testclient import TestClient

from tests.test_resumes import _pdf_bytes


def _auth_headers(client: TestClient, prefix: str = "clar") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Clar Tester"},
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


def test_clarifications_halt_and_resume_agent_run(client: TestClient) -> None:
    headers = _auth_headers(client)
    _upload_resume(client, headers)

    created = client.post("/api/v1/agent/match-runs", json={}, headers=headers)
    assert created.status_code == 201, created.text
    run = created.json()
    assert run["status"] == "awaiting_user", run
    assert run["step_records"][-1]["tool"] == "ask_user"
    assert run["output"]["clarifications"]

    listed = client.get("/api/v1/agent/clarifications?status=pending", headers=headers)
    assert listed.status_code == 200, listed.text
    items = listed.json()
    by_key = {item["fact_key"]: item for item in items}
    assert {"preference.remote_pref", "contact.country", "preference.years_experience"} <= set(
        by_key
    )
    assert all(item["status"] == "pending" for item in items)

    remote_id = by_key["preference.remote_pref"]["id"]
    bad = client.post(
        f"/api/v1/agent/clarifications/{remote_id}/answer",
        json={"answer": "moon"},
        headers=headers,
    )
    assert bad.status_code == 422, bad.text

    # Rerunning before answering keeps the same pending requests (bounded, deduped).
    rerun = client.post("/api/v1/agent/match-runs", json={}, headers=headers)
    assert rerun.status_code == 201, rerun.text
    assert rerun.json()["status"] == "awaiting_user"
    pending_again = client.get(
        "/api/v1/agent/clarifications?status=pending", headers=headers
    ).json()
    assert {item["id"] for item in pending_again} == {item["id"] for item in items}

    answers = {
        "preference.remote_pref": "hybrid",
        "contact.country": "in",
        "preference.years_experience": 5,
    }
    for key, value in answers.items():
        response = client.post(
            f"/api/v1/agent/clarifications/{by_key[key]['id']}/answer",
            json={"answer": value},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "answered"
        assert body["fact_key"] == key
        assert body["answered_at"]

    replay = client.post(
        f"/api/v1/agent/clarifications/{remote_id}/answer",
        json={"answer": "onsite"},
        headers=headers,
    )
    assert replay.status_code == 409, replay.text

    me = client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200, me.text
    profile = me.json()["profile"]
    assert profile["remote_pref"] == "hybrid"
    assert profile["country"] == "IN"
    assert profile["years_experience"] == 5

    final = client.post("/api/v1/agent/match-runs", json={}, headers=headers)
    assert final.status_code == 201, final.text
    final_run = final.json()
    assert final_run["status"] == "succeeded", final_run
    tools = [step["tool"] for step in final_run["step_records"]]
    assert "ask_user" not in tools
    assert "save_matches" in tools

    assert (
        client.get("/api/v1/agent/clarifications?status=pending", headers=headers).json() == []
    )


def test_clarifications_are_user_scoped(client: TestClient) -> None:
    owner = _auth_headers(client, "clarowner")
    intruder = _auth_headers(client, "clarintruder")
    _upload_resume(client, owner)
    created = client.post("/api/v1/agent/match-runs", json={}, headers=owner)
    assert created.status_code == 201, created.text
    pending = client.get("/api/v1/agent/clarifications?status=pending", headers=owner).json()
    assert pending
    clarification_id = pending[0]["id"]

    assert client.get("/api/v1/agent/clarifications", headers=intruder).json() == []
    forbidden = client.post(
        f"/api/v1/agent/clarifications/{clarification_id}/answer",
        json={"answer": "remote"},
        headers=intruder,
    )
    assert forbidden.status_code == 404, forbidden.text
    assert (
        client.get("/api/v1/agent/clarifications?status=nonsense", headers=owner).status_code
        == 422
    )
