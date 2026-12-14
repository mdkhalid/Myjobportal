from __future__ import annotations

import re
from typing import Any

from app.modules.matching.scoring import normalize_skill

YEAR_RE = re.compile(r"(?:19|20)\d{2}")
_NUMBER_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def _norm(value: object) -> str:
    return str(value or "").strip().lower()


def _is_year(token: str) -> bool:
    return bool(re.fullmatch(r"(?:19|20)\d{2}", token))


def _numbers(text: str) -> set[str]:
    """Normalized numeric tokens in text, excluding calendar years."""
    found: set[str] = set()
    for raw in _NUMBER_RE.findall(text):
        cleaned = raw.replace(",", "")
        if _is_year(cleaned):
            continue
        try:
            found.add("%g" % float(cleaned))
        except ValueError:
            continue
    return found


def validate_tailored(
    master: dict[str, Any], tailored: dict[str, Any], job_title: str = ""
) -> dict[str, Any]:
    violations: list[str] = []

    master_skills = {normalize_skill(str(s)) for s in (master.get("skills") or [])}
    tailored_skills = {normalize_skill(str(s)) for s in (tailored.get("skills") or [])}
    invented_skills = sorted(tailored_skills - master_skills)
    if invented_skills:
        violations.append(f"Skills not in master resume: {', '.join(invented_skills[:5])}")

    master_experience = [e for e in (master.get("experience") or []) if isinstance(e, dict)]

    def resolve(exp: dict[str, Any]) -> dict[str, Any] | None:
        index = exp.get("source_index")
        if isinstance(index, int) and not isinstance(index, bool):
            if 0 <= index < len(master_experience):
                return master_experience[index]
            return None
        key = (_norm(exp.get("company")), _norm(exp.get("title")))
        for candidate in master_experience:
            if (_norm(candidate.get("company")), _norm(candidate.get("title"))) == key:
                return candidate
        return None

    for exp in tailored.get("experience") or []:
        if not isinstance(exp, dict):
            violations.append("Tailored experience entry is not an object.")
            continue
        source = resolve(exp)
        if master_experience and source is None:
            violations.append(
                "Experience not found in master resume: "
                f"{exp.get('title') or '?'} at {exp.get('company') or '?'}"
            )
            continue
        if source is None:
            continue

        for field in ("company", "title", "start", "end"):
            if _norm(exp.get(field)) != _norm(source.get(field)):
                violations.append(
                    f"Experience {field} differs from master resume: "
                    f"{exp.get(field)!r} != {source.get(field)!r}"
                )

        allowed_years: set[str] = set()
        for timeframe in (source.get("start"), source.get("end")):
            allowed_years.update(YEAR_RE.findall(str(timeframe or "")))
        allowed_numbers: set[str] = set()
        for bullet in source.get("bullets") or []:
            text = str(bullet)
            allowed_years.update(YEAR_RE.findall(text))
            allowed_numbers.update(_numbers(text))

        for bullet in exp.get("bullets") or []:
            if not isinstance(bullet, str):
                continue
            for year in sorted(set(YEAR_RE.findall(bullet)) - allowed_years):
                violations.append(f"Bullet year not in master resume: {year}")
            for number in sorted(_numbers(bullet) - allowed_numbers):
                violations.append(f"Bullet metric not in master resume: {number}")

    # Summary/headline may only reuse numbers grounded in the master resume
    # (or the job title, which the tailor appends verbatim in "...for {title}.").
    summary_allowed: set[str] = set()
    summary_allowed.update(_numbers(job_title))
    for raw_text in (master.get("summary"), master.get("headline")):
        summary_allowed.update(_numbers(str(raw_text or "")))
    for skill in master.get("skills") or []:
        summary_allowed.update(_numbers(str(skill)))
    for exp in master_experience:
        for bullet in exp.get("bullets") or []:
            summary_allowed.update(_numbers(str(bullet)))
    for field in ("summary", "headline"):
        value = tailored.get(field)
        if isinstance(value, str) and value:
            for number in sorted(_numbers(value) - summary_allowed):
                violations.append(f"{field.capitalize()} metric not in master resume: {number}")

    allowed_tech = set(master_skills)
    for exp in master_experience:
        for tech in exp.get("technologies") or []:
            allowed_tech.add(normalize_skill(str(tech)))
    for exp in tailored.get("experience") or []:
        if not isinstance(exp, dict):
            continue
        for tech in exp.get("technologies") or []:
            if normalize_skill(str(tech)) not in allowed_tech:
                violations.append(f"Technology not in master resume: {tech}")

    master_projects = master.get("projects") or []
    if master_projects:
        project_ids: set[str] = set()
        for project in master_projects:
            if isinstance(project, dict):
                for key in ("name", "title"):
                    if project.get(key):
                        project_ids.add(_norm(project[key]))
            elif isinstance(project, str):
                project_ids.add(_norm(project))
        for project in tailored.get("projects") or []:
            identifier = None
            if isinstance(project, dict):
                identifier = project.get("name") or project.get("title")
            elif isinstance(project, str):
                identifier = project
            if identifier and _norm(identifier) not in project_ids:
                violations.append(f"Project not in master resume: {identifier}")

    education = tailored.get("education") or []
    master_education = master.get("education") or []
    if education and master_education:
        master_by_institution = {
            _norm(e.get("institution")): e for e in master_education if isinstance(e, dict)
        }
        for edu in education:
            if not isinstance(edu, dict) or not edu.get("institution"):
                continue
            master_edu = master_by_institution.get(_norm(edu["institution"]))
            if master_edu is None:
                violations.append(
                    f"Education not found in master resume: {edu.get('institution')}"
                )
            elif edu.get("degree") and master_edu.get("degree"):
                if _norm(edu["degree"]) != _norm(master_edu["degree"]):
                    violations.append(
                        f"Education degree differs from master resume: {edu.get('degree')!r}"
                    )

    return {"passed": not violations, "violations": violations}
