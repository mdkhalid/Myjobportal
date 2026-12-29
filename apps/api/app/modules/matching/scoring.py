from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from app.db.models import Job, UserProfile
from app.modules.memory.preferences import learned_adjustment

SKILL_SYNONYMS: dict[str, str] = {
    "js": "javascript",
    "postgres": "postgresql",
    "pg": "postgresql",
    "k8s": "kubernetes",
    "ml": "machine learning",
}


def normalize_skill(skill: str) -> str:
    cleaned = skill.strip().lower()
    return SKILL_SYNONYMS.get(cleaned, cleaned)


def _profile_skills(profile: UserProfile, parsed: dict[str, Any] | None) -> set[str]:
    skills: set[str] = set()
    for raw in profile.skills or []:
        if isinstance(raw, dict):
            name = str(raw.get("name") or "")
        else:
            name = str(raw)
        if name:
            skills.add(normalize_skill(name))
    if parsed:
        for raw in parsed.get("skills") or []:
            skills.add(normalize_skill(str(raw)))
    return skills


def _job_skills(job: Job) -> set[str]:
    skills = {normalize_skill(str(s)) for s in (job.skills or [])}
    text = f"{job.title} {job.description}".lower()
    for keyword in (
        "python",
        "fastapi",
        "react",
        "typescript",
        "postgresql",
        "kubernetes",
        "docker",
        "redis",
    ):
        if keyword in text:
            skills.add(keyword)
    return skills


def _semantic_score(resume_text: str, job: Job) -> float:
    if not resume_text.strip():
        return 50.0
    resume_words = set(re.findall(r"[a-z0-9+#.]+", resume_text.lower()))
    job_words = set(re.findall(r"[a-z0-9+#.]+", f"{job.title} {job.description}".lower()))
    if not resume_words or not job_words:
        return 50.0
    overlap = len(resume_words & job_words)
    coverage = overlap / max(1, min(len(resume_words), len(job_words)))
    return round(min(100.0, coverage * 220), 2)


def _skill_score(user_skills: set[str], job_skills: set[str]) -> tuple[float, list[str]]:
    if not job_skills:
        return 70.0, []
    matched = user_skills & job_skills
    missing = sorted(job_skills - user_skills)
    score = round((len(matched) / len(job_skills)) * 100, 2)
    return score, missing


def _experience_score(profile: UserProfile, parsed: dict[str, Any] | None, job: Job) -> float:
    years = profile.years_experience
    if years is None and parsed:
        years_match = re.search(r"(\d+)\s*\+?\s*years", str(parsed.get("summary") or ""), re.I)
        years = float(years_match.group(1)) if years_match else None
    required_match = re.search(r"(\d+)\s*\+?\s*years", job.description, re.I)
    if years is None or not required_match:
        return 70.0
    required = float(required_match.group(1))
    if years >= required:
        return 100.0
    return round(max(0.0, (float(years) / required) * 100), 2)


def _location_score(profile: UserProfile, job: Job) -> float:
    pref = (
        profile.remote_pref.value
        if hasattr(profile.remote_pref, "value")
        else str(profile.remote_pref)
    )
    job_remote = (
        job.remote_type.value if hasattr(job.remote_type, "value") else str(job.remote_type)
    )
    if job_remote == "remote" and pref in ("remote", "unknown"):
        return 100.0
    if job_remote == pref:
        return 100.0
    if pref == "remote" and job_remote == "hybrid":
        return 70.0
    if pref == "unknown":
        return 70.0
    return 40.0


def _seniority_score(profile: UserProfile, job: Job) -> float:
    job_level = job.seniority.value if hasattr(job.seniority, "value") else str(job.seniority)
    years = profile.years_experience
    if years is None:
        return 70.0
    if job_level in ("senior", "lead", "principal") and years < 3:
        return 40.0
    if job_level == "junior" and years > 8:
        return 55.0
    return 90.0


def _recency_score(job: Job) -> float:
    posted = job.posted_at
    if posted is None:
        return 60.0
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    age_days = max(0.0, (datetime.now(timezone.utc) - posted).total_seconds() / 86400)
    result: float = round(100 * (0.5 ** (age_days / 14)), 2)
    return result


def score_job(
    *,
    profile: UserProfile,
    parsed: dict[str, Any] | None,
    resume_text: str,
    job: Job,
    preferences: dict[str, Any] | None = None,
    global_preferences: dict[str, Any] | None = None,
    company_name: str | None = None,
    vector_similarity: float | None = None,
    vector_weight: float = 0.0,
) -> dict[str, Any]:
    user_skills = _profile_skills(profile, parsed)
    job_skills = _job_skills(job)
    semantic = _semantic_score(resume_text, job)
    skill, missing = _skill_score(user_skills, job_skills)
    experience = _experience_score(profile, parsed, job)
    location = _location_score(profile, job)
    seniority = _seniority_score(profile, job)
    recency = _recency_score(job)

    composite = (
        0.40 * semantic
        + 0.25 * skill
        + 0.15 * experience
        + 0.10 * location
        + 0.05 * seniority
        + 0.05 * recency
    )

    preference_points, preference_reasons = learned_adjustment(
        preferences,
        company_name=company_name,
        skills=job_skills,
        remote_type=job.remote_type,
        seniority=job.seniority,
        employment_type=job.employment_type,
        region=job.region,
    )
    composite = max(0.0, min(100.0, composite + preference_points))

    # Global de-identified trend blend (capped ±3 pts by default; see
    # memory.global_preferences). Applied only with thresholded weights.
    from app.modules.memory.global_preferences import global_adjustment

    global_points, global_reasons = global_adjustment(
        global_preferences,
        remote_type=job.remote_type,
        seniority=job.seniority,
        employment_type=job.employment_type,
        region=job.region,
    )
    composite = max(0.0, min(100.0, composite + global_points))

    # Hybrid vector fusion (only when both the job and resume have vectors;
    # callers pass similarity=None otherwise): convex blend toward the
    # vector-derived score, annotated in the rationale.
    vector_points: float | None = None
    if vector_similarity is not None and vector_weight > 0:
        weight = max(0.0, min(1.0, float(vector_weight)))
        vector_score = max(0.0, min(1.0, float(vector_similarity))) * 100.0
        blended = (1.0 - weight) * composite + weight * vector_score
        vector_points = round(blended - composite, 2)
        composite = max(0.0, min(100.0, blended))

    strengths: list[str] = []
    matched = sorted(user_skills & job_skills)
    if matched:
        strengths.append(f"Matches {len(matched)} job skill(s): {', '.join(matched[:4])}")
    if semantic >= 70:
        strengths.append("Resume content closely aligns with the job description.")
    if experience >= 90:
        strengths.append("Experience level matches the posting.")
    if preference_points >= 5:
        strengths.append(
            f"Learned preferences add {preference_points:+.1f} pts to this score."
        )
    if vector_points is not None and vector_points >= 5:
        strengths.append(
            f"Semantic (vector) similarity adds {vector_points:+.1f} pts to this score."
        )

    concerns: list[str] = []
    if missing:
        concerns.append(f"Missing skills: {', '.join(missing[:4])}")
    if location < 60:
        concerns.append("Location/remote preference may not align.")
    if preference_points <= -5:
        concerns.append(
            f"Learned preferences subtract {abs(preference_points):.1f} pts from this score."
        )

    summary = f"{round(composite)}% fit — " + (
        f"strong match on {', '.join(matched[:3])}." if matched else "partial skill overlap."
    )
    if missing:
        summary += f" Gaps: {', '.join(missing[:3])}."
    if preference_reasons:
        summary += f" Learned preferences adjusted fit by {preference_points:+.1f} pts."
    if vector_points is not None and vector_points != 0:
        summary += f" Hybrid semantic recall adjusted fit by {vector_points:+.1f} pts."
    if global_points != 0:
        summary += f" Global trends adjusted fit by {global_points:+.1f} pts."

    def _evidence(term: str, field: str, text: str) -> dict[str, Any]:
        idx = text.lower().find(term.lower())
        return {
            "text": term,
            "field": field,
            "start": idx if idx >= 0 else 0,
            "end": (idx + len(term)) if idx >= 0 else len(term),
        }

    rationale: dict[str, Any] = {
        "summary": summary,
        "strengths": [
            {
                "text": s,
                "evidence": [_evidence(matched[0], "description", job.description)]
                if matched
                else [],
            }
            for s in strengths
        ]
        or [{"text": "Resume aligns with the role.", "evidence": []}],
        "concerns": [
            {
                "text": c,
                "evidence": [_evidence(m, "description", job.description) for m in missing[:2]],
            }
            for c in concerns
        ],
        "learned_preferences": preference_reasons,
        "preference_adjustment": preference_points,
        "global_preferences": global_reasons,
        "global_adjustment": global_points,
        "vector_similarity": vector_similarity,
        "vector_adjustment": vector_points,
    }

    return {
        "score": round(composite, 2),
        "semantic_score": semantic,
        "skill_score": skill,
        "experience_score": experience,
        "location_score": location,
        "seniority_score": seniority,
        "recency_score": recency,
        "llm_score": None,
        "missing_skills": missing,
        "preference_adjustment": preference_points,
        "preference_reasons": preference_reasons,
        "global_adjustment": global_points,
        "global_reasons": global_reasons,
        "vector_similarity": vector_similarity,
        "vector_adjustment": vector_points,
        "rationale": rationale,
    }
