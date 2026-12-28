"""Bounded matching-agent tools.

The agent loop may only touch data through these functions (AGENT.md §3.1):
search_jobs / get_job / get_user_facts / get_master_resume /
score_candidates / save_matches. No free-form DB or browser access.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ApiError
from app.db.models import (
    Job,
    JobStatus,
    Match,
    MatchStatus,
    ParseStatus,
    Resume,
    ResumeKind,
    User,
    UserFact,
    UserProfile,
)
from app.modules.agent.evidence import find_evidence
from app.modules.matching.scoring import _job_skills, _profile_skills, normalize_skill, score_job
from app.modules.memory.service import get_confirmed_facts
from app.modules.resumes.service import resume_text_for_matching

MODEL_VERSION = "matching-agent-v2-deterministic+preferences"


def skill_fact_ids(facts: list[UserFact]) -> dict[str, str]:
    """Map normalized skill -> confirmed fact id (skill facts only)."""
    mapping: dict[str, str] = {}
    for fact in facts:
        if fact.kind == "skill" and isinstance(fact.value, str):
            mapping[normalize_skill(fact.value)] = str(fact.id)
        elif fact.kind == "skill" and fact.fact_key.startswith("skill."):
            mapping[fact.fact_key.removeprefix("skill.")] = str(fact.id)
    return mapping


async def get_master_resume_tool(
    db: AsyncSession, user_id: str, resume_id: str | None = None
) -> Resume:
    if resume_id:
        resume = await db.get(Resume, resume_id)
        if resume is None or str(resume.user_id) != user_id:
            raise ApiError(404, "NOT_FOUND", "Resume not found.")
        return resume
    resume = await db.scalar(
        select(Resume)
        .where(
            Resume.user_id == user_id,
            Resume.kind == ResumeKind.master,
            Resume.parse_status == ParseStatus.parsed,
        )
        .order_by(Resume.created_at.desc())
    )
    if resume is None:
        raise ApiError(422, "VALIDATION_ERROR", "Upload and parse a resume before matching.")
    return resume


async def get_user_facts_tool(db: AsyncSession, user_id: str) -> list[UserFact]:
    """Confirmed facts only; unconfirmed facts never enter agent context."""
    return await get_confirmed_facts(db, user_id)


def rank_jobs_by_terms(jobs: list[Job], terms: list[str]) -> list[Job]:
    """Stable local pre-ranking by plan-term hits (title/description/tags).

    Pure and bounded: jobs with more term hits sort first; ties keep the
    incoming (recency) order. Used only to prioritize the fixed fetch
    window — hard filters remain the SQL profile filters in search_jobs_tool.
    """
    if not terms:
        return list(jobs)
    needles = [term.strip().lower() for term in terms if term.strip()]

    def hits(job: Job) -> int:
        haystack = " ".join(
            [
                job.title or "",
                job.description or "",
                " ".join(str(tag) for tag in (job.tags or [])),
                " ".join(str(skill) for skill in (job.skills or [])),
            ]
        ).lower()
        return sum(1 for needle in needles if needle in haystack)

    return sorted(jobs, key=lambda job: -hits(job))


async def search_jobs_tool(
    db: AsyncSession, *, profile: UserProfile, limit: int = 200
) -> list[Job]:
    """Hard filters come from stored profile fields, applied in SQL."""
    stmt = (
        select(Job)
        .where(Job.status == JobStatus.active)
        .options(selectinload(Job.company))
        .order_by(Job.posted_at.desc().nullslast(), Job.created_at.desc())
        .limit(limit)
    )
    remote = (
        profile.remote_pref.value
        if hasattr(profile.remote_pref, "value")
        else str(profile.remote_pref)
    )
    if remote and remote != "unknown":
        from app.db.models import RemoteType

        stmt = stmt.where(Job.remote_type == RemoteType(remote))
    if profile.country:
        stmt = stmt.where(Job.country == profile.country)
    rows = await db.scalars(stmt)
    return list(rows.all())


async def get_job_tool(db: AsyncSession, job_id: str) -> Job:
    job = await db.get(Job, job_id)
    if job is None:
        raise ApiError(404, "NOT_FOUND", "Job not found.")
    return job


def _term_variants(skill: str) -> list[str]:
    variants = [skill]
    for alias, canonical in (("postgresql", "postgres"), ("javascript", "js")):
        if skill == alias:
            variants.append(canonical)
    return variants


def score_candidates_tool(
    *,
    profile: UserProfile,
    parsed: dict[str, Any] | None,
    facts: list[UserFact],
    jobs: list[Job],
    preferences: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Deterministic scoring + evidence-cited evaluation per candidate."""
    resume_text = resume_text_for_matching(parsed)
    user_skills = _profile_skills(profile, parsed)
    fact_by_skill = skill_fact_ids(facts)
    evaluations: list[dict[str, Any]] = []

    for job in jobs:
        result = score_job(
            profile=profile,
            parsed=parsed,
            resume_text=resume_text,
            job=job,
            preferences=preferences,
            company_name=job.company.name if job.company else None,
        )
        job_skills = _job_skills(job)
        matched = sorted(user_skills & job_skills)
        missing = [str(s) for s in result["missing_skills"]]

        strengths: list[dict[str, Any]] = []
        for skill in matched[:4]:
            evidence = find_evidence(
                _term_variants(skill), title=job.title, description=job.description
            )
            if evidence is None:
                continue
            strengths.append(
                {
                    "text": f"Has {skill} experience",
                    "resume_fact_id": fact_by_skill.get(skill),
                    "job_evidence": evidence,
                }
            )

        gaps: list[dict[str, Any]] = []
        for skill in missing[:3]:
            evidence = find_evidence(
                _term_variants(skill), title=job.title, description=job.description
            )
            if evidence is None:
                continue
            gaps.append(
                {
                    "text": f"No {skill} in confirmed facts",
                    "resume_fact_id": None,
                    "job_evidence": evidence,
                }
            )

        fallback = result["rationale"] if isinstance(result["rationale"], dict) else {}
        evaluations.append(
            {
                "job_id": str(job.id),
                "score": float(result["score"]),
                "semantic_score": result["semantic_score"],
                "skill_score": result["skill_score"],
                "experience_score": result["experience_score"],
                "location_score": result["location_score"],
                "seniority_score": result["seniority_score"],
                "recency_score": result["recency_score"],
                "llm_score": result["llm_score"],
                "missing_skills": missing,
                "preference_adjustment": float(result.get("preference_adjustment") or 0.0),
                "preference_reasons": list(result.get("preference_reasons") or []),
                "summary": str(fallback.get("summary") or ""),
                "strengths": strengths,
                "gaps": gaps,
                "fallback_rationale": fallback,
            }
        )

    evaluations.sort(key=lambda item: float(item["score"]), reverse=True)
    return evaluations


def fallback_rationale(evaluation: dict[str, Any]) -> dict[str, Any]:
    """Deterministic rationale used when evidence validation fails."""
    return {
        "summary": evaluation.get("summary", ""),
        "strengths": evaluation.get("fallback_rationale", {}).get("strengths", []),
        "concerns": evaluation.get("fallback_rationale", {}).get("concerns", []),
        "gaps": evaluation.get("gaps", []),
        "learned_preferences": evaluation.get("preference_reasons", []),
        "preference_adjustment": evaluation.get("preference_adjustment", 0.0),
        "evidence_valid": False,
    }


def agent_rationale(evaluation: dict[str, Any], *, agent_run_id: str) -> dict[str, Any]:
    return {
        "summary": evaluation.get("summary", ""),
        "strengths": evaluation.get("strengths", []),
        "gaps": evaluation.get("gaps", []),
        "concerns": [
            {"text": str(gap.get("text", "")), "evidence": []} for gap in evaluation.get("gaps", [])
        ],
        "agent_run_id": agent_run_id,
        "learned_preferences": evaluation.get("preference_reasons", []),
        "preference_adjustment": evaluation.get("preference_adjustment", 0.0),
        "evidence_valid": bool(evaluation.get("evidence_valid", True)),
    }


async def save_matches_tool(
    db: AsyncSession,
    user: User,
    resume: Resume,
    evaluations: list[dict[str, Any]],
    *,
    allowed_job_ids: set[str],
    agent_run_id: str,
) -> int:
    """Persist evaluations. Rejects any job_id search_jobs did not return."""
    unknown = [
        str(item["job_id"]) for item in evaluations if str(item["job_id"]) not in allowed_job_ids
    ]
    if unknown:
        raise ApiError(
            422, "AGENT_JOB_NOT_RETRIEVED", "Agent cannot persist jobs it did not retrieve."
        )

    now = datetime.now(timezone.utc)
    for evaluation in evaluations:
        rationale = (
            evaluation["persisted_rationale"]
            if "persisted_rationale" in evaluation
            else agent_rationale(evaluation, agent_run_id=agent_run_id)
        )
        stmt = pg_insert(Match).values(
            user_id=user.id,
            job_id=evaluation["job_id"],
            resume_id=resume.id,
            score=evaluation["score"],
            semantic_score=evaluation["semantic_score"],
            skill_score=evaluation["skill_score"],
            experience_score=evaluation["experience_score"],
            location_score=evaluation["location_score"],
            seniority_score=evaluation["seniority_score"],
            recency_score=evaluation["recency_score"],
            llm_score=evaluation["llm_score"],
            rationale=rationale,
            missing_skills=evaluation["missing_skills"],
            status=MatchStatus.new,
            model_version=MODEL_VERSION,
        )
        # On rerun, scores update but user status (saved/dismissed/applied) is preserved.
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_id", "job_id"],
            set_={
                "resume_id": resume.id,
                "score": evaluation["score"],
                "semantic_score": evaluation["semantic_score"],
                "skill_score": evaluation["skill_score"],
                "experience_score": evaluation["experience_score"],
                "location_score": evaluation["location_score"],
                "seniority_score": evaluation["seniority_score"],
                "recency_score": evaluation["recency_score"],
                "llm_score": evaluation["llm_score"],
                "rationale": rationale,
                "missing_skills": evaluation["missing_skills"],
                "model_version": MODEL_VERSION,
                "updated_at": now,
            },
        )
        await db.execute(stmt)
    await db.flush()
    return len(evaluations)
