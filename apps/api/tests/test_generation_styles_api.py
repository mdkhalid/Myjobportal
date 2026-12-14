from fastapi.testclient import TestClient

from tests.test_batches_api import _auth_headers, _setup


def _master_resume_id(client: TestClient, headers: dict[str, str]) -> str:
    resumes = client.get("/api/v1/resumes?kind=master", headers=headers)
    assert resumes.status_code == 200, resumes.text
    parsed = [r for r in resumes.json() if r["parse_status"] == "parsed"]
    assert parsed, "setup resume must be parsed"
    return parsed[0]["id"]


def _create(client: TestClient, headers: dict[str, str], job_id: str, resume_id: str, style: str):
    return client.post(
        "/api/v1/generations",
        json={
            "job_id": job_id,
            "resume_id": resume_id,
            "type": "tailored_resume",
            "style": style,
        },
        headers=headers,
    )


def test_generation_styles_persist_and_validate(client: TestClient) -> None:
    headers = _auth_headers(client, "styles")
    job_id = _setup(client, headers)
    resume_id = _master_resume_id(client, headers)

    invalid = _create(client, headers, job_id, resume_id, "fancy")
    assert invalid.status_code == 422, invalid.text

    created = _create(client, headers, job_id, resume_id, "modern")
    assert created.status_code == 202, created.text
    generation_id = created.json()["generation_id"]

    fetched = client.get(f"/api/v1/generations/{generation_id}", headers=headers)
    assert fetched.status_code == 200, fetched.text
    body = fetched.json()
    assert body["style"] == "modern"
    assert body["status"] == "succeeded"
    assert body["pdf_available"] is True

    # Same resume/job/type with a different style is a distinct generation.
    compact = _create(client, headers, job_id, resume_id, "compact")
    assert compact.status_code == 202, compact.text
    assert compact.json()["generation_id"] != generation_id

    # Re-requesting the same style is idempotent.
    again = _create(client, headers, job_id, resume_id, "modern")
    assert again.status_code == 202, again.text
    assert again.json()["generation_id"] == generation_id
