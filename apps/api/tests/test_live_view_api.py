from urllib.parse import urlparse

from fastapi.testclient import TestClient

from tests.test_batches_api import _auth_headers, _setup
from tests.test_browser_api import SEEDED_ADAPTER_DOMAINS, _domain


def _attempt_on_seeded_adapter(client: TestClient, headers: dict[str, str]) -> tuple[str, str, str]:
    """Create a real apply attempt on a seeded-adapter job; return (batch, item, attempt)."""
    jobs = client.get("/api/v1/jobs?limit=100", headers=headers).json()["items"]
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
        return batch["id"], item_id, attempt.json()["id"]
    raise AssertionError("no seeded-adapter job found in test data")


def test_live_view_requires_reviewed_adapter_and_ownership(client: TestClient) -> None:
    headers = _auth_headers(client, "liveapi")
    intruder = _auth_headers(client, "intruder")
    _setup(client, headers)
    _batch_id, _item_id, attempt_id = _attempt_on_seeded_adapter(client, headers)

    # Unknown attempt ids are hidden.
    missing = client.post(
        "/api/v1/agent/apply/attempts/00000000-0000-0000-0000-000000000000/live-view",
        headers=headers,
    )
    assert missing.status_code == 404, missing.text

    # Seeded adapters are allowlisted but ToS-unreviewed: live view is gated.
    blocked = client.post(
        f"/api/v1/agent/apply/attempts/{attempt_id}/live-view", headers=headers
    )
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["error"]["code"] == "ADAPTER_TOS_NOT_REVIEWED"

    # Another user cannot see or drive the attempt's live view at all.
    base = f"/api/v1/agent/apply/attempts/{attempt_id}/live-view"
    assert client.post(base, headers=intruder).status_code == 404
    assert client.get(f"{base}/frame", headers=intruder).status_code == 404
    # Frame endpoint never returns a screenshot without an active session.
    frame = client.get(f"{base}/frame", headers=headers)
    assert frame.status_code in (403, 404, 503), frame.text
    assert urlparse("https://greenhouse.io").hostname == "greenhouse.io"
