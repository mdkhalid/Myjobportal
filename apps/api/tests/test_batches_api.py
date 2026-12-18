import uuid

from fastapi.testclient import TestClient

from tests.test_resumes import _pdf_bytes


def _auth_headers(client: TestClient, prefix: str = "batch") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Batch Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _setup(client: TestClient, headers: dict[str, str]) -> str:
    upload = client.post(
        "/api/v1/resumes",
        files={"file": ("cv.pdf", _pdf_bytes(), "application/pdf")},
        headers=headers,
    )
    assert upload.status_code == 202, upload.text
    jobs = client.get("/api/v1/jobs?limit=100", headers=headers)
    assert jobs.status_code == 200, jobs.text
    items = jobs.json()["items"]
    assert items, "expected at least one seeded job in the test database"
    return str(items[0]["id"])


def _create_batch(client: TestClient, headers: dict[str, str], job_ids: list[str]) -> dict:
    response = client.post(
        "/api/v1/batches",
        json={"selection": {"mode": "selected", "job_ids": job_ids}},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_batch_create_preflight_start_and_guards(client: TestClient) -> None:
    headers = _auth_headers(client)
    job_id = _setup(client, headers)
    bogus = str(uuid.uuid4())

    created = _create_batch(client, headers, [job_id, job_id, bogus])
    assert created["status"] == "draft"
    preflight = created["preflight"]
    assert preflight["accepted"] == [job_id]
    reasons = {item["job_id"]: item["reason"] for item in preflight["exclusions"]}
    assert reasons == {job_id: "duplicate", bogus: "job_not_found"}
    assert isinstance(preflight["portals"], list)
    assert isinstance(preflight["consents_required"], list)
    assert set(preflight["consents_required"]) <= set(preflight["portals"])
    quota = preflight["quota"]
    assert quota["accepted"] == 1
    assert quota["sufficient"] is True
    assert quota["shortfalls"] == {}
    assert {
        "monthly_generation_limit",
        "monthly_application_limit",
        "daily_batch_limit",
    } <= set(quota["quotas"])
    assert quota["quotas"]["monthly_generation_limit"]["limit"] == 200
    assert created["items"][0]["stage"] == "queued"

    started = client.post(f"/api/v1/batches/{created['id']}/start", headers=headers)
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["status"] == "completed"
    assert body["succeeded"] == 1
    item = body["items"][0]
    assert item["stage"] == "generated"
    assert item["generation_id"]

    # Guards: restart/retry/cancel on a finished batch are state errors.
    assert client.post(f"/api/v1/batches/{created['id']}/start", headers=headers).status_code == 409
    assert (
        client.post(f"/api/v1/batches/{created['id']}/cancel", headers=headers).status_code == 409
    )
    retry = client.post(
        f"/api/v1/batches/{created['id']}/items/{item['id']}/retry", headers=headers
    )
    assert retry.status_code == 409, retry.text


def test_batch_pause_then_start(client: TestClient) -> None:
    headers = _auth_headers(client)
    job_id = _setup(client, headers)
    created = _create_batch(client, headers, [job_id])

    paused = client.post(f"/api/v1/batches/{created['id']}/pause", headers=headers)
    assert paused.status_code == 200, paused.text
    assert paused.json()["status"] == "paused"

    resumed = client.post(f"/api/v1/batches/{created['id']}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "completed"


def test_batch_cross_user_is_404(client: TestClient) -> None:
    headers = _auth_headers(client)
    intruder = _auth_headers(client, "intruder")
    job_id = _setup(client, headers)
    created = _create_batch(client, headers, [job_id])

    assert client.get(f"/api/v1/batches/{created['id']}", headers=intruder).status_code == 404
    assert (
        client.post(f"/api/v1/batches/{created['id']}/start", headers=intruder).status_code == 404
    )
    assert (
        client.get(f"/api/v1/batches/{created['id']}/stream", headers=intruder).status_code == 404
    )
    assert client.get("/api/v1/batches", headers=intruder).json() == []
