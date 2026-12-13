from __future__ import annotations

import re
from typing import Any

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")
YEAR_RE = re.compile(r"(19|20)\d{2}")
SKILL_KEYWORDS = [
    "python",
    "fastapi",
    "django",
    "flask",
    "react",
    "typescript",
    "javascript",
    "postgresql",
    "postgres",
    "redis",
    "docker",
    "kubernetes",
    "aws",
    "gcp",
    "azure",
    "machine learning",
    "llm",
    "pytorch",
    "tensorflow",
    "sql",
    "graphql",
    "rest",
    "mongodb",
    "mysql",
    "git",
    "ci/cd",
    "linux",
    "java",
    "spring",
    "node",
    "testing",
    "pytest",
    "agile",
    "scrum",
]


def _find_email(text: str) -> str:
    match = EMAIL_RE.search(text)
    return match.group(0) if match else ""


def _find_phone(text: str) -> str:
    match = PHONE_RE.search(text)
    return match.group(0).strip() if match else ""


def _find_name(lines: list[str]) -> str:
    for line in lines[:5]:
        candidate = line.strip()
        if candidate and "@" not in candidate and len(candidate.split()) <= 4:
            return candidate.title()
    return ""


def _find_links(text: str) -> dict[str, str]:
    links: dict[str, str] = {}
    lower = text.lower()
    for label in ("linkedin", "github", "portfolio"):
        idx = lower.find(label)
        if idx >= 0:
            urls = re.findall(r"https?://[^\s)]+", text[idx : idx + 300])
            if urls:
                links[label] = urls[0]
    return links


def _extract_skills(text: str) -> list[str]:
    lower = text.lower()
    found = [skill for skill in SKILL_KEYWORDS if skill in lower]
    return sorted(set(found))


def parse_resume_text(text: str) -> dict[str, Any]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    name = _find_name(lines)
    email = _find_email(text)
    phone = _find_phone(text)
    years = sorted({int(y) for y in YEAR_RE.findall(text)})
    skills = _extract_skills(text)
    links = _find_links(text)

    summary = ""
    if len(lines) > 1:
        summary = " ".join(lines[1:4])[:500]

    parsed: dict[str, Any] = {
        "contact": {
            "name": name,
            "email": email,
            "phone": phone,
            "location": "",
            "links": links,
        },
        "headline": "",
        "summary": summary,
        "skills": skills,
        "experience": [
            {
                "company": "",
                "title": "",
                "start": f"{min(years)}-01" if years else "",
                "end": "",
                "location": "",
                "bullets": [line for line in lines if len(line) > 40][:5],
                "technologies": skills[:5],
            }
        ]
        if lines
        else [],
        "education": [],
        "projects": [],
        "certifications": [],
        "languages": [],
        "confidence": {
            "overall": 0.65 if email and name else 0.45,
            "experience": 0.55,
            "skills": 0.7 if skills else 0.4,
        },
        "raw_lines": lines[:120],
    }
    return parsed


def resume_to_text(parsed: dict[str, Any]) -> str:
    parts: list[str] = []
    contact = parsed.get("contact") or {}
    if contact.get("name"):
        parts.append(str(contact["name"]))
    if parsed.get("headline"):
        parts.append(str(parsed["headline"]))
    if parsed.get("summary"):
        parts.append(str(parsed["summary"]))
    skills = parsed.get("skills") or []
    if skills:
        parts.append("Skills: " + ", ".join(str(s) for s in skills))
    for exp in parsed.get("experience") or []:
        if not isinstance(exp, dict):
            continue
        title = str(exp.get("title") or "")
        company = str(exp.get("company") or "")
        if title or company:
            parts.append(f"{title} at {company}".strip())
        for bullet in exp.get("bullets") or []:
            parts.append(str(bullet))
    return "\n".join(parts)
