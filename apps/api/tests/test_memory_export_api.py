import io
import uuid
import zipfile

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "export") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Export Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _seed_memory(client: TestClient, headers: dict[str, str]) -> dict:
    fact = client.post(
        "/api/v1/memory/facts",
        json={
            "kind": "contact",
            "fact_key": "contact.email",
            "value": "exporter@example.com",
            "source": "user_edit",
        },
        headers=headers,
    )
    assert fact.status_code == 201, fact.text
    answer = client.post(
        "/api/v1/memory/answers",
        json={
            "question_text": "Are you authorized to work in the EU?",
            "answer": True,
            "answer_type": "boolean",
            "consent_to_reuse": True,
        },
        headers=headers,
    )
    assert answer.status_code == 201, answer.text
    toggled = client.post(
        "/api/v1/memory/preferences/toggle", json={"enabled": False}, headers=headers
    )
    assert toggled.status_code == 200, toggled.text
    return {"fact": fact.json(), "answer": answer.json()}


def test_export_flow_returns_202_status_and_zip(client: TestClient) -> None:
    headers = _auth_headers(client)
    seeded = _seed_memory(client, headers)

    created = client.post("/api/v1/memory/export", headers=headers)
    assert created.status_code == 202, created.text
    body = created.json()
    assert body["task_id"]
    assert body["status"] == "succeeded"  # inline execution (house pattern)

    status = client.get(f"/api/v1/memory/export/{body['task_id']}", headers=headers)
    assert status.status_code == 200, status.text
    payload = status.json()
    assert payload["status"] == "succeeded"
    assert payload["download_url"] == f"/api/v1/memory/export/{body['task_id']}/download"
    assert payload["expires_at"] is not None
    assert payload["counts"]["facts"] >= 1
    assert payload["counts"]["answers"] == 1
    assert payload["counts"]["consents"] >= 1
    assert payload["error"] is None

    downloaded = client.get(payload["download_url"], headers=headers)
    assert downloaded.status_code == 200, downloaded.text
    assert downloaded.headers["content-type"].startswith("application/zip")
    assert "memory-export.zip" in downloaded.headers["content-disposition"]
    archive = zipfile.ZipFile(io.BytesIO(downloaded.content))
    assert archive.testzip() is None
    for name in ("manifest.json", "facts.json", "answers.json", "consents.json", "events.json"):
        assert name in archive.namelist()

    facts = archive.read("facts.json").decode()
    assert seeded["fact"]["id"] in facts
    assert "exporter@example.com" in facts
    answers = archive.read("answers.json").decode()
    assert seeded["answer"]["id"] in answers
    consents = archive.read("consents.json").decode()
    assert "memory_learning" in consents
    assert '"granted": false' in consents


def test_export_is_owner_scoped(client: TestClient) -> None:
    owner = _auth_headers(client, "owner")
    intruder = _auth_headers(client, "intruder")
    _seed_memory(client, owner)

    created = client.post("/api/v1/memory/export", headers=owner)
    assert created.status_code == 202, created.text
    task_id = created.json()["task_id"]

    assert client.get(f"/api/v1/memory/export/{task_id}", headers=intruder).status_code == 404
    assert (
        client.get(f"/api/v1/memory/export/{task_id}/download", headers=intruder).status_code
        == 404
    )
    assert client.get(f"/api/v1/memory/export/{uuid.uuid4()}", headers=owner).status_code == 404
    assert (
        client.get(f"/api/v1/memory/export/{uuid.uuid4()}/download", headers=owner).status_code
        == 404
    )


def test_export_requires_auth_and_is_post_only(client: TestClient) -> None:
    assert client.post("/api/v1/memory/export").status_code in (401, 403)
    assert client.get(f"/api/v1/memory/export/{uuid.uuid4()}").status_code in (401, 403)

    headers = _auth_headers(client)
    # The old synchronous JSON download (GET without a task id) is gone.
    assert client.get("/api/v1/memory/export", headers=headers).status_code == 405


def test_export_notification_is_published(client: TestClient) -> None:
    headers = _auth_headers(client)
    created = client.post("/api/v1/memory/export", headers=headers)
    assert created.status_code == 202, created.text

    notifications = client.get("/api/v1/notifications", headers=headers)
    assert notifications.status_code == 200, notifications.text
    types = {item["type"] for item in notifications.json()["items"]}
    assert "memory.export_ready" in types
