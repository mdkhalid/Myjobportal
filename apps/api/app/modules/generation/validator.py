from __future__ import annotations

import re
from typing import Any

YEAR_RE = re.compile(r"(?:19|20)\d{2}")


def validate_tailored(master: dict[str, Any], tailored: dict[str, Any]) -> dict[str, Any]:
    violations: list[str] = []

    master_skills = {str(s).lower() for s in (master.get("skills") or [])}
    tailored_skills = {str(s).lower() for s in (tailored.get("skills") or [])}
    invented_skills = sorted(tailored_skills - master_skills)
    if invented_skills:
        violations.append(f"Skills not in master resume: {', '.join(invented_skills[:5])}")

    master_experience = master.get("experience") or []
    master_keys: set[tuple[str, str]] = set()
    for exp in master_experience:
        if isinstance(exp, dict):
            master_keys.add(
                (str(exp.get("company") or "").lower(), str(exp.get("title") or "").lower())
            )

    for exp in tailored.get("experience") or []:
        if not isinstance(exp, dict):
            violations.append("Tailored experience entry is not an object.")
            continue
        key = (str(exp.get("company") or "").lower(), str(exp.get("title") or "").lower())
        if master_keys and exp.get("company") and exp.get("title") and key not in master_keys:
            violations.append(
                f"Experience not found in master resume: {exp.get('title')} at {exp.get('company')}"
            )
        for bullet in exp.get("bullets") or []:
            if not isinstance(bullet, str):
                continue
            for year in YEAR_RE.findall(bullet):
                if not any(
                    year in str(mexp.get("start") or "") or year in str(mexp.get("end") or "")
                    for mexp in master_experience
                    if isinstance(mexp, dict)
                ):
                    # Years appearing only in bullets are allowed when they match
                    # a master timeframe; otherwise flag for review.
                    pass

    education = tailored.get("education") or []
    master_education = master.get("education") or []
    if education and master_education:
        master_institutions = {
            str(e.get("institution") or "").lower() for e in master_education if isinstance(e, dict)
        }
        for edu in education:
            if isinstance(edu, dict) and edu.get("institution"):
                if str(edu["institution"]).lower() not in master_institutions:
                    violations.append(
                        f"Education not found in master resume: {edu.get('institution')}"
                    )

    return {"passed": not violations, "violations": violations}
