import io
import json
import uuid
import zipfile

from fastapi.testclient import TestClient

from tests.test_resumes import _pdf_bytes


def _auth_headers(client: TestClient, prefix: str = "memory") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Memory Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _export_sections(client: TestClient, headers: dict[str, str]) -> dict:
    created = client.post("/api/v1/memory/export", headers=headers)
    assert created.status_code == 202, created.text
    task_id = created.json()["task_id"]
    status = client.get(f"/api/v1/memory/export/{task_id}", headers=headers)
    assert status.status_code == 200, status.text
    assert status.json()["status"] == "succeeded", status.text
    assert status.json()["download_url"] == f"/api/v1/memory/export/{task_id}/download"
    downloaded = client.get(status.json()["download_url"], headers=headers)
    assert downloaded.status_code == 200, downloaded.text
    archive = zipfile.ZipFile(io.BytesIO(downloaded.content))
    return {
        name: json.loads(archive.read(name))
        for name in archive.namelist()
        if name.endswith(".json")
    }


def test_fact_crud_confirm_and_forget(client: TestClient) -> None:
    headers = _auth_headers(client)
    created = client.post(
        "/api/v1/memory/facts",
        json={
            "kind": "authorization",
            "fact_key": "authorization.work_eu",
            "value": True,
            "source": "user_edit",
            "confidence": 0.9,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    fact = created.json()
    assert fact["confirmed_at"] is None
    assert fact["version"] == 1

    listed = client.get("/api/v1/memory/facts?kind=authorization", headers=headers)
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["items"]] == [fact["id"]]

    confirmed = client.post(f"/api/v1/memory/facts/{fact['id']}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["confirmed_at"] is not None

    only_confirmed = client.get("/api/v1/memory/facts?confirmed_only=true", headers=headers)
    assert [item["id"] for item in only_confirmed.json()["items"]] == [fact["id"]]

    patched = client.patch(
        f"/api/v1/memory/facts/{fact['id']}",
        json={"value": False},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["value"] is False
    assert patched.json()["version"] == 2
    assert patched.json()["confirmed_at"] is None

    provenance = client.get(f"/api/v1/memory/provenance/fact/{fact['id']}", headers=headers)
    assert provenance.status_code == 200, provenance.text
    types = {event["type"] for event in provenance.json()["history"]}
    assert {"fact.created", "fact.confirmed", "fact.updated"} <= types

    assert client.delete(f"/api/v1/memory/facts/{fact['id']}", headers=headers).status_code == 204
    listed = client.get("/api/v1/memory/facts", headers=headers)
    assert listed.json()["items"] == []


def test_fact_cross_user_access_is_404(client: TestClient) -> None:
    owner = _auth_headers(client, "owner")
    intruder = _auth_headers(client, "intruder")
    created = client.post(
        "/api/v1/memory/facts",
        json={
            "kind": "contact",
            "fact_key": "contact.phone",
            "value": "+100",
            "source": "user_edit",
        },
        headers=owner,
    )
    assert created.status_code == 201, created.text
    fact_id = created.json()["id"]

    for response in (
        client.patch(f"/api/v1/memory/facts/{fact_id}", json={"value": "+200"}, headers=intruder),
        client.post(f"/api/v1/memory/facts/{fact_id}/confirm", headers=intruder),
        client.get(f"/api/v1/memory/provenance/fact/{fact_id}", headers=intruder),
        client.delete(f"/api/v1/memory/facts/{fact_id}", headers=intruder),
    ):
        assert response.status_code == 404, response.text

    listed = client.get("/api/v1/memory/facts", headers=intruder)
    assert listed.json()["items"] == []


def test_invalid_kind_rejected(client: TestClient) -> None:
    headers = _auth_headers(client)
    response = client.post(
        "/api/v1/memory/facts",
        json={"kind": "nope", "fact_key": "x", "value": 1},
        headers=headers,
    )
    assert response.status_code == 422, response.text


def test_resume_upload_creates_unconfirmed_facts(client: TestClient) -> None:
    headers = _auth_headers(client)
    upload = client.post(
        "/api/v1/resumes",
        files={"file": ("cv.pdf", _pdf_bytes(), "application/pdf")},
        headers=headers,
    )
    assert upload.status_code == 202, upload.text

    listed = client.get("/api/v1/memory/facts?limit=100", headers=headers)
    assert listed.status_code == 200, listed.text
    by_key = {item["fact_key"]: item for item in listed.json()["items"]}
    assert by_key["contact.email"]["value"] == "priya@example.com"
    assert by_key["contact.email"]["source"] == "resume"
    assert by_key["contact.email"]["confirmed_at"] is None
    assert by_key["skill.python"]["value"] == "python"

    # Saving corrections (profile confirm step) confirms the facts.
    resume_id = upload.json()["resume_id"]
    detail = client.get(f"/api/v1/resumes/{resume_id}", headers=headers).json()
    patched = client.patch(
        f"/api/v1/resumes/{resume_id}", json={"parsed": detail["parsed"]}, headers=headers
    )
    assert patched.status_code == 200, patched.text
    listed = client.get("/api/v1/memory/facts?confirmed_only=true&limit=100", headers=headers)
    confirmed_keys = {item["fact_key"] for item in listed.json()["items"]}
    assert "contact.email" in confirmed_keys


def test_profile_patch_creates_confirmed_facts(client: TestClient) -> None:
    headers = _auth_headers(client)
    response = client.patch(
        "/api/v1/users/me/profile",
        json={"headline": "Staff Engineer", "skills": ["Go"]},
        headers=headers,
    )
    assert response.status_code == 200, response.text

    listed = client.get("/api/v1/memory/facts?confirmed_only=true", headers=headers)
    by_key = {item["fact_key"]: item for item in listed.json()["items"]}
    assert by_key["headline"]["value"] == "Staff Engineer"
    assert by_key["headline"]["source"] == "user_edit"
    assert by_key["skill.go"]["value"] == "Go"


def test_sync_and_export_endpoints(client: TestClient) -> None:
    headers = _auth_headers(client)
    upload = client.post(
        "/api/v1/resumes",
        files={"file": ("cv.pdf", _pdf_bytes(), "application/pdf")},
        headers=headers,
    )
    assert upload.status_code == 202, upload.text

    listed = client.get("/api/v1/memory/facts?limit=100", headers=headers)
    for item in listed.json()["items"]:
        assert (
            client.delete(f"/api/v1/memory/facts/{item['id']}", headers=headers).status_code == 204
        )

    synced = client.post(
        "/api/v1/memory/facts/sync", json={"resume_id": upload.json()["resume_id"]}, headers=headers
    )
    assert synced.status_code == 200, synced.text
    assert synced.json()["created"] >= 3

    sections = _export_sections(client, headers)
    assert sections["facts.json"]
    assert any(event["type"] == "fact.created" for event in sections["events.json"])
