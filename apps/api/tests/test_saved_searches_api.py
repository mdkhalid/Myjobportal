import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "savedsearch") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "correct-horse-battery",
            "full_name": "Saved Search Tester",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_saved_search_crud_evaluate_and_isolation(client: TestClient) -> None:
    headers = _auth_headers(client)
    intruder = _auth_headers(client, "intruder")

    bad = client.post(
        "/api/v1/searches/saved",
        json={"name": "Bad", "filters": {"remote_type": "teleport"}},
        headers=headers,
    )
    assert bad.status_code == 422, bad.text

    created = client.post(
        "/api/v1/searches/saved",
        json={
            "name": "Remote backend 70+",
            "filters": {"remote_type": "remote", "q": "backend"},
            "min_score": 70,
            "alerts_enabled": True,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    search = created.json()
    assert search["filters"]["q"] == "backend"
    assert search["last_run_at"] is None

    listed = client.get("/api/v1/searches/saved", headers=headers)
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["items"]] == [search["id"]]

    evaluated = client.post(
        f"/api/v1/searches/saved/{search['id']}/evaluate", headers=headers
    )
    assert evaluated.status_code == 200, evaluated.text
    assert evaluated.json()["candidates"] == 0  # fresh user has no matches yet
    assert evaluated.json()["alerted"] == 0

    patched = client.patch(
        f"/api/v1/searches/saved/{search['id']}",
        json={"alerts_enabled": False, "min_score": 85},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["alerts_enabled"] is False
    assert patched.json()["min_score"] == 85

    # Cross-user access is hidden.
    assert (
        client.patch(
            f"/api/v1/searches/saved/{search['id']}",
            json={"alerts_enabled": True},
            headers=intruder,
        ).status_code
        == 404
    )
    assert (
        client.post(f"/api/v1/searches/saved/{search['id']}/evaluate", headers=intruder).status_code
        == 404
    )
    assert client.get("/api/v1/searches/saved", headers=intruder).json()["items"] == []

    assert (
        client.delete(f"/api/v1/searches/saved/{search['id']}", headers=headers).status_code
        == 204
    )
    assert client.get("/api/v1/searches/saved", headers=headers).json()["items"] == []
    assert (
        client.delete(f"/api/v1/searches/saved/{search['id']}", headers=headers).status_code
        == 404
    )
