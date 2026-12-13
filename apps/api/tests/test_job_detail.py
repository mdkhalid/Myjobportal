import uuid

from fastapi.testclient import TestClient


def test_job_detail_returns_description(client: TestClient) -> None:
    email = f"detail-{uuid.uuid4().hex[:8]}@example.com"
    signup = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Detail Tester"},
    )
    assert signup.status_code == 201, signup.text
    headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}

    listed = client.get("/api/v1/jobs?limit=1", headers=headers)
    assert listed.status_code == 200, listed.text
    job_id = listed.json()["items"][0]["id"]

    detail = client.get(f"/api/v1/jobs/{job_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["id"] == job_id
    assert body["description"]
    assert body["apply_url"]

    missing = client.get(f"/api/v1/jobs/{uuid.uuid4()}", headers=headers)
    assert missing.status_code == 404, missing.text
