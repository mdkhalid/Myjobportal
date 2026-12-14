from urllib.parse import urlparse

from fastapi.testclient import TestClient

from tests.test_batches_api import _auth_headers, _setup

SEEDED_ADAPTER_DOMAINS = {"greenhouse.io", "lever.co", "ashbyhq.com"}


def _domain(url: str) -> str:
    return (urlparse(url).hostname or "").removeprefix("www.")


def test_real_run_blocked_by_tos_gate_and_never_submits(client: TestClient) -> None:
    headers = _auth_headers(client, "browserapi")
    _setup(client, headers)
    jobs = client.get("/api/v1/jobs?limit=100", headers=headers).json()["items"]

    found = None
    for job in jobs[:50]:
        detail = client.get(f"/api/v1/jobs/{job['id']}", headers=headers)
        if detail.status_code != 200:
            continue
        if _domain(detail.json().get("apply_url") or "") not in SEEDED_ADAPTER_DOMAINS:
            continue
        created = client.post(
            "/api/v1/batches",
            json={"selection": {"mode": "selected", "job_ids": [job["id"]]}},
            headers=headers,
        )
        assert created.status_code == 201, created.text
        batch = created.json()
        started = client.post(f"/api/v1/batches/{batch['id']}/start", headers=headers)
        assert started.status_code == 200, started.text
        item_id = started.json()["items"][0]["id"]
        attempt = client.post(
            "/api/v1/agent/apply/attempts",
            json={"batch_id": batch["id"], "item_id": item_id, "dry_run": False},
            headers=headers,
        )
        assert attempt.status_code == 201, attempt.text
        body = attempt.json()
        assert body["stage"] != "submitted"
        if "adapter_tos_not_reviewed" in (body["error"] or ""):
            found = body
            break

    assert found is not None, "expected an allowlisted-but-unreviewed job in seeded data"
    assert found["stage"] == "failed"
    assert found["evidence"]["checklist"]["adapter_tos_reviewed"] is False
    assert found["evidence"].get("submitted") is not True
