import io
import json
import uuid
import zipfile

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, prefix: str = "answers") -> dict[str, str]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Answer Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _create_answer(headers: dict[str, str], client: TestClient, **overrides: object) -> dict:
    payload: dict[str, object] = {
        "question_text": "Are you authorized to work in the EU?",
        "answer": True,
        "answer_type": "boolean",
        "consent_to_reuse": True,
    }
    payload.update(overrides)
    response = client.post("/api/v1/memory/answers", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _export_sections(client: TestClient, headers: dict[str, str]) -> dict:
    created = client.post("/api/v1/memory/export", headers=headers)
    assert created.status_code == 202, created.text
    task_id = created.json()["task_id"]
    status = client.get(f"/api/v1/memory/export/{task_id}", headers=headers)
    assert status.status_code == 200, status.text
    assert status.json()["status"] == "succeeded", status.text
    downloaded = client.get(status.json()["download_url"], headers=headers)
    assert downloaded.status_code == 200, downloaded.text
    archive = zipfile.ZipFile(io.BytesIO(downloaded.content))
    return {
        name: json.loads(archive.read(name))
        for name in archive.namelist()
        if name.endswith(".json")
    }


def test_answer_crud_confirm_patch_and_forget(client: TestClient) -> None:
    headers = _auth_headers(client)
    answer = _create_answer(headers, client)
    assert answer["confirmed_at"] is None
    assert answer["consent_to_reuse"] is True
    assert answer["version"] == 1

    # Re-posting the same normalized question updates rather than duplicates.
    again = _create_answer(headers, client, answer=False)
    assert again["id"] == answer["id"]
    assert again["version"] == 2
    assert again["answer"] is False

    confirmed = client.post(f"/api/v1/memory/answers/{answer['id']}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["confirmed_at"] is not None

    patched = client.patch(
        f"/api/v1/memory/answers/{answer['id']}",
        json={"consent_to_reuse": False},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["consent_to_reuse"] is False
    assert patched.json()["confirmed_at"] is None
    assert patched.json()["version"] == 3

    provenance = client.get(f"/api/v1/memory/provenance/answer/{answer['id']}", headers=headers)
    assert provenance.status_code == 200, provenance.text
    assert provenance.json()["answer"]["id"] == answer["id"]
    types = {event["type"] for event in provenance.json()["history"]}
    assert {"answer.created", "answer.updated", "answer.confirmed"} <= types

    assert (
        client.delete(f"/api/v1/memory/answers/{answer['id']}", headers=headers).status_code
        == 204
    )
    assert client.get("/api/v1/memory/answers", headers=headers).json()["items"] == []


def test_answer_search_ranks_by_similarity(client: TestClient) -> None:
    headers = _auth_headers(client)
    _create_answer(headers, client)
    _create_answer(
        headers,
        client,
        question_text="What is your notice period?",
        answer="30 days",
        answer_type="text",
    )

    response = client.get(
        "/api/v1/memory/answers?q=Are you authorized to work in the EU?",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert items[0]["question_text"] == "Are you authorized to work in the EU?"
    assert items[0]["score"] == 1.0


def test_answer_invalid_type_and_cross_user(client: TestClient) -> None:
    headers = _auth_headers(client)
    intruder = _auth_headers(client, "intruder")
    answer = _create_answer(headers, client)

    bad = client.post(
        "/api/v1/memory/answers",
        json={"question_text": "Q?", "answer": 1, "answer_type": "nope"},
        headers=headers,
    )
    assert bad.status_code == 422, bad.text

    assert (
        client.post(f"/api/v1/memory/answers/{answer['id']}/confirm", headers=intruder).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/memory/answers/{answer['id']}", json={"answer": False}, headers=intruder
        ).status_code
        == 404
    )
    assert client.get("/api/v1/memory/answers", headers=intruder).json()["items"] == []


def test_forget_entity_and_export_include_answers(client: TestClient) -> None:
    headers = _auth_headers(client)
    answer = _create_answer(headers, client)

    sections = _export_sections(client, headers)
    assert [item["id"] for item in sections["answers.json"]] == [answer["id"]]

    forgotten = client.post(
        "/api/v1/memory/forget",
        json={"entity": "answer", "id": answer["id"]},
        headers=headers,
    )
    assert forgotten.status_code == 204, forgotten.text
    assert client.get("/api/v1/memory/answers", headers=headers).json()["items"] == []

    unsupported = client.post(
        "/api/v1/memory/forget", json={"entity": "nope", "id": "x"}, headers=headers
    )
    assert unsupported.status_code == 422, unsupported.text
