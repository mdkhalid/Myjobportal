from __future__ import annotations

from typing import Any

from app.modules.matching.scoring import normalize_skill


def _job_keywords(text: str) -> list[str]:
    lowered = text.lower()
    keywords = [
        kw
        for kw in (
            "python",
            "fastapi",
            "postgresql",
            "redis",
            "docker",
            "kubernetes",
            "react",
            "typescript",
            "aws",
            "graphql",
            "testing",
            "pytest",
        )
        if kw in lowered
    ]
    return keywords


def tailor_resume(master: dict[str, Any], job_title: str, job_description: str) -> dict[str, Any]:
    master_skills = [str(s) for s in (master.get("skills") or [])]
    job_skills = set(_job_keywords(f"{job_title} {job_description}"))
    normalized_master = {normalize_skill(s): s for s in master_skills}

    prioritized = [normalized_master[k] for k in sorted(job_skills) if k in normalized_master]
    rest = [s for s in master_skills if s not in prioritized]
    ordered_skills = prioritized + rest

    summary_parts: list[str] = []
    headline = str(master.get("headline") or "")
    if headline:
        summary_parts.append(headline)
    if master.get("summary"):
        summary_parts.append(str(master["summary"]))
    if prioritized:
        summary_parts.append(
            f"Relevant experience with {', '.join(prioritized[:4])} for {job_title}."
        )
    summary = " ".join(summary_parts).strip()

    keywords = _job_keywords(job_description)
    experience: list[dict[str, Any]] = []
    for index, exp in enumerate(master.get("experience") or []):
        if not isinstance(exp, dict):
            continue
        bullets: list[str] = []
        for bullet in exp.get("bullets") or []:
            text = str(bullet)
            lowered = text.lower()
            if any(kw in lowered for kw in keywords):
                bullets.append(text)
            else:
                bullets.append(text)
        experience.append(
            {
                "source_index": index,
                "company": exp.get("company") or "",
                "title": exp.get("title") or "",
                "start": exp.get("start") or "",
                "end": exp.get("end") or "",
                "location": exp.get("location") or "",
                "bullets": bullets,
                "technologies": list(exp.get("technologies") or []),
            }
        )

    if not experience and master.get("raw_lines"):
        experience = [
            {
                "source_index": 0,
                "company": "",
                "title": "",
                "start": "",
                "end": "",
                "location": "",
                "bullets": [str(line) for line in (master.get("raw_lines") or [])[:4]],
                "technologies": ordered_skills[:5],
            }
        ]

    return {
        "contact": dict(master.get("contact") or {}),
        "headline": headline,
        "summary": summary,
        "skills": ordered_skills,
        "experience": experience,
        "education": list(master.get("education") or []),
        "projects": list(master.get("projects") or []),
        "certifications": list(master.get("certifications") or []),
        "languages": list(master.get("languages") or []),
        "keyword_coverage": {
            "matched": prioritized,
            "missing": sorted(job_skills - {normalize_skill(s) for s in master_skills}),
        },
        "change_log": [{"section": "skills", "change": "reordered by job relevance"}],
    }
