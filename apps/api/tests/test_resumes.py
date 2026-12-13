import io
import uuid

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient) -> dict[str, str]:
    email = f"resume-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "correct-horse-battery", "full_name": "Resume Tester"},
    )
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _pdf_bytes() -> bytes:
    # Minimal valid PDF with extractable text.
    text = (
        "Priya Sharma\n"
        "priya@example.com\n"
        "+91 9876543210\n"
        "Senior Backend Engineer with Python FastAPI PostgreSQL Redis Docker experience.\n"
        "Built APIs with FastAPI and PostgreSQL. Used Redis for caching.\n"
    )
    lines = text.strip().split("\n")
    commands = ["BT /F1 12 Tf 14 TL 50 750 Td"]
    for index, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if index == 0:
            commands.append(f"({escaped}) Tj")
        else:
            commands.append(f"T* ({escaped}) Tj")
    commands.append("ET")
    stream = ("\n".join(commands)).encode()
    page = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        page,
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = io.BytesIO()
    pdf.write(b"%PDF-1.4\n")
    offsets: list[int] = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(pdf.tell())
        pdf.write(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref_pos = pdf.tell()
    pdf.write(f"xref\n0 {len(objects) + 1}\n".encode())
    pdf.write(b"0000000000 65535 f \n")
    for offset in offsets:
        pdf.write(f"{offset:010d} 00000 n \n".encode())
    trailer = f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF"
    pdf.write(trailer.encode())
    return pdf.getvalue()


def test_upload_and_parse_pdf(client: TestClient) -> None:
    headers = _auth_headers(client)
    response = client.post(
        "/api/v1/resumes",
        files={"file": ("cv.pdf", _pdf_bytes(), "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["resume_id"]

    resume_id = body["resume_id"]
    detail = client.get(f"/api/v1/resumes/{resume_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    data = detail.json()
    assert data["parse_status"] == "parsed"
    assert data["parsed"]["contact"]["email"] == "priya@example.com"
    assert "python" in data["parsed"]["skills"]


def test_upload_rejects_unsupported_type(client: TestClient) -> None:
    headers = _auth_headers(client)
    response = client.post(
        "/api/v1/resumes",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        headers=headers,
    )
    assert response.status_code == 415
