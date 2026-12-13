from __future__ import annotations

import html
from typing import Any


def _escape(value: object) -> str:
    return html.escape(str(value or ""))


def render_resume_html(data: dict[str, Any]) -> str:
    contact_raw = data.get("contact") or {}
    contact: dict[str, Any] = contact_raw if isinstance(contact_raw, dict) else {}
    skills_raw = data.get("skills") or []
    skills: list[Any] = list(skills_raw) if isinstance(skills_raw, list) else []
    experience_raw = data.get("experience") or []
    experience: list[Any] = list(experience_raw) if isinstance(experience_raw, list) else []

    skill_items = "".join(f"<li>{_escape(s)}</li>" for s in skills)
    exp_blocks: list[str] = []
    for exp in experience:
        if not isinstance(exp, dict):
            continue
        title = _escape(exp.get("title") or "")
        company = _escape(exp.get("company") or "")
        bullets_raw = exp.get("bullets") or []
        bullets_list = list(bullets_raw) if isinstance(bullets_raw, list) else []
        bullets = "".join(f"<li>{_escape(b)}</li>" for b in bullets_list)
        period = f"{_escape(exp.get('start') or '')} - {_escape(exp.get('end') or 'Present')}"
        exp_blocks.append(
            f"<section><h3>{title} — {company}</h3>"
            f"<p class='period'>{period}</p><ul>{bullets}</ul></section>"
        )

    meta_line = " · ".join(
        _escape(part)
        for part in (
            contact.get("email") or "",
            contact.get("phone") or "",
            contact.get("location") or "",
        )
    )
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
body {{ font-family: Helvetica, Arial, sans-serif; margin: 40px; color: #111; }}
h1 {{ font-size: 22px; margin-bottom: 4px; }}
h2 {{ font-size: 14px; text-transform: uppercase; }}
h2 {{ border-bottom: 1px solid #999; padding-bottom: 4px; }}
.period {{ color: #555; font-size: 12px; }}
.meta {{ color: #444; font-size: 13px; }}
</style></head><body>
<h1>{_escape(contact.get("name") or "Candidate")}</h1>
<p class="meta">{meta_line}</p>
<h2>Summary</h2><p>{_escape(data.get("summary") or "")}</p>
<h2>Skills</h2><ul>{skill_items}</ul>
<h2>Experience</h2>{"".join(exp_blocks)}
</body></html>"""


def render_pdf_bytes(data: dict[str, Any]) -> bytes:
    """Render a minimal PDF without external binaries.

    Keeps Phase 1 dependency-light: the HTML is the source of truth and the
    PDF embeds the same text so it stays downloadable and ATS-parseable.
    A headless-browser renderer can replace this in later phases.
    """
    html_text = render_resume_html(data)
    contact_raw = data.get("contact") or {}
    contact: dict[str, Any] = contact_raw if isinstance(contact_raw, dict) else {}
    skills_raw = data.get("skills") or []
    skills: list[Any] = list(skills_raw) if isinstance(skills_raw, list) else []
    lines = [
        str(contact.get("name") or "Candidate"),
        str(data.get("summary") or ""),
        "Skills: " + ", ".join(str(s) for s in skills),
    ]
    experience_raw = data.get("experience") or []
    experience: list[Any] = list(experience_raw) if isinstance(experience_raw, list) else []
    for exp in experience:
        if isinstance(exp, dict):
            lines.append(f"{exp.get('title') or ''} — {exp.get('company') or ''}")
            bullets_raw = exp.get("bullets") or []
            bullets: list[Any] = list(bullets_raw) if isinstance(bullets_raw, list) else []
            for bullet in bullets:
                lines.append(f"- {bullet}")

    def esc(text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    commands = ["BT /F1 11 Tf 14 TL 50 750 Td"]
    for line in lines:
        commands.append(f"({esc(line)[:140]}) Tj T*")
    commands.append("ET")
    stream = ("\n".join(commands) + "\n%HTML%\n" + html_text).encode("utf-8", errors="ignore")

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
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets:
        out.extend(f"{offset:010d} 00000 n \n".encode())
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    )
    return bytes(out)
