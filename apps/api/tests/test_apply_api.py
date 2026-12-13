from fastapi.testclient import TestClient

from tests.test_batches_api import _auth_headers, _setup


def test_apply_attempt_blocked_for_non_allowlisted_portal(client: TestClient) -> None:
    headers = _auth_headers(client, "apply")
    intruder = _auth_headers(client, "intruder")
    _setup(client, headers)
    job_ids = [
        str(item["id"])
        for item in client.get("/api/v1/jobs?limit=5", headers=headers).json()["items"]
    ]

    created = client.post(
        "/api/v1/batches",
        json={"selection": {"mode": "selected", "job_ids": job_ids}},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    batch = created.json()
    started = client.post(f"/api/v1/batches/{batch['id']}/start", headers=headers)
    assert started.status_code == 200, started.text

    body = None
    item_id = None
    for item in started.json()["items"]:
        attempt = client.post(
            "/api/v1/agent/apply/attempts",
            json={"batch_id": batch["id"], "item_id": item["id"], "dry_run": True},
            headers=headers,
        )
        assert attempt.status_code == 201, attempt.text
        if "portal_not_allowlisted" in (attempt.json()["error"] or ""):
            body = attempt.json()
            item_id = item["id"]
            break
    assert body is not None, "expected one non-allowlisted job among the seeded jobs"
    assert body["stage"] == "failed"
    assert body["evidence"]["checklist"]["adapter_allowlisted"] is False

    fetched = client.get(f"/api/v1/agent/apply/attempts/{body['id']}", headers=headers)
    assert fetched.status_code == 200, fetched.text
    assert (
        client.get(f"/api/v1/agent/apply/attempts/{body['id']}", headers=intruder).status_code
        == 404
    )

    sensitive = client.post(
        f"/api/v1/batches/{batch['id']}/handoff/{item_id}",
        json={"answers": {"otp_code": "123456"}},
        headers=headers,
    )
    assert sensitive.status_code == 422, sensitive.text
