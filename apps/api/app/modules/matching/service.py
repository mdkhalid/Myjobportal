from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ApiError
from app.db.models import (
    Company,
    Job,
    JobStatus,
    Match,
    MatchStatus,
    ParseStatus,
    Resume,
    TaskRun,
    TaskStatus,
    User,
    UserProfile,
)
from app.modules.matching.schemas import MatchOut, MatchPageOut, SkillGapOut, SkillGapsOut
from app.modules.matching.scoring import score_job
from app.modules.memory.preferences import get_learned_weights, record_preference_signal
from app.modules.notifications.service import publish_notification
from app.modules.resumes.service import resume_text_for_matching

MODEL_VERSION = "scoring-v2-deterministic+preferences"


def _encode_cursor(payload: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()


def _decode_cursor(cursor: str | None) -> dict[str, Any]:
    if not cursor:
        return {}
    try:
        decoded: dict[str, Any] = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        return decoded
    except Exception:
        return {}


def _match_out(match: Match, job: Job) -> MatchOut:
    from app.modules.jobs.service import _card

    rationale = match.rationale if isinstance(match.rationale, dict) else {}
    breakdown = {
        "semantic": match.semantic_score,
        "skills": match.skill_score,
        "experience": match.experience_score,
        "location": match.location_score,
        "seniority": match.seniority_score,
        "recency": match.recency_score,
        "llm": match.llm_score,
        "preference": rationale.get("preference_adjustment"),
    }
    return MatchOut(
        id=str(match.id),
        score=float(match.score),
        score_breakdown=breakdown,
        job=_card(job, set()),
        missing_skills=list(match.missing_skills or []),
        rationale=match.rationale if isinstance(match.rationale, dict) else None,
        status=match.status.value if isinstance(match.status, MatchStatus) else str(match.status),
        created_at=match.created_at.isoformat() if match.created_at else None,
    )


async def _latest_master_resume(db: AsyncSession, user_id: str, resume_id: str | None) -> Resume:
    if resume_id:
        resume = await db.get(Resume, resume_id)
        if resume is None or str(resume.user_id) != user_id:
            raise ApiError(404, "NOT_FOUND", "Resume not found.")
        return resume
    resume = await db.scalar(
        select(Resume)
        .where(Resume.user_id == user_id, Resume.parse_status == ParseStatus.parsed)
        .order_by(Resume.created_at.desc())
    )
    if resume is None:
        raise ApiError(422, "VALIDATION_ERROR", "Upload and parse a resume before matching.")
    return resume


async def _find_active_matching_task(
    db: AsyncSession,
    user_id: str,
) -> TaskRun | None:
    """Find a running or queued matching task for a user.

    Returns the most recent active task, or None if there is no active task.
    """
    from app.db.models import TaskStatus as TS

    stmt = (
        select(TaskRun)
        .where(TaskRun.user_id == user_id)
        .where(TaskRun.status.in_({TS.queued, TS.running}))
        .order_by(TaskRun.created_at.desc())
        .limit(1)
    )
    row = await db.execute(stmt)
    return row.scalar_one_or_none()


async def run_matching(
    db: AsyncSession,
    user: User,
    resume_id: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    # Debounce: if a matching run is already in progress for this user,
    # cancel the superseded task and start a fresh one.
    existing = await _find_active_matching_task(db, str(user.id))
    if existing is not None:
        existing.status = TaskStatus.cancelled
        existing.error = "Superseded by new matching run"
        existing.finished_at = datetime.now(timezone.utc)
        await db.commit()

    resume = await _latest_master_resume(db, str(user.id), resume_id)
    profile = await db.get(UserProfile, user.id)
    if profile is None:
        profile = UserProfile(user_id=user.id)
        db.add(profile)
        await db.flush()

    parsed = resume.parsed_json if isinstance(resume.parsed_json, dict) else None
    resume_text = resume_text_for_matching(parsed)

    from app.core.config import get_settings
    from app.integrations.llm import embeddings_enabled
    from app.integrations.vector import get_vector_store
    from app.integrations.vector.embeddings import embed_or_none

    settings = get_settings()
    vector_by_job: dict[str, float] = {}
    if embeddings_enabled():
        resume_embedding = resume.embedding
        if resume_embedding is None:
            resume_embedding = await embed_or_none(resume_text)
            if resume_embedding is not None:
                resume.embedding = resume_embedding
                await db.flush()
        if resume_embedding is not None:
            try:
                found = await get_vector_store(db).similar_jobs(
                    embedding=resume_embedding, limit=settings.hybrid_recall_limit
                )
                vector_by_job = {str(row["job_id"]): float(row["similarity"]) for row in found}
            except Exception:
                vector_by_job = {}

    jobs = (
        await db.scalars(
            select(Job)
            .where(Job.status == JobStatus.active)
            .options(selectinload(Job.company))
            .order_by(Job.posted_at.desc().nullslast(), Job.created_at.desc())
            .limit(200)
        )
    ).all()
    if vector_by_job:
        missing_ids = [
            job_id for job_id in vector_by_job if job_id not in {str(j.id) for j in jobs}
        ]
        if missing_ids:
            extra = (
                await db.scalars(
                    select(Job)
                    .where(Job.id.in_(missing_ids), Job.status == JobStatus.active)
                    .options(selectinload(Job.company))
                )
            ).all()
            jobs = [*jobs, *extra]

    learned = await get_learned_weights(db, str(user.id))
    from app.modules.memory.global_preferences import get_global_weights

    global_weights = await get_global_weights(db)
    scored: list[tuple[float, Job, dict[str, Any]]] = []
    for job in jobs:
        result = score_job(
            profile=profile,
            parsed=parsed,
            resume_text=resume_text,
            job=job,
            preferences=learned or None,
            global_preferences=global_weights or None,
            company_name=job.company.name if job.company else None,
            vector_similarity=vector_by_job.get(str(job.id)),
            vector_weight=settings.hybrid_vector_weight if vector_by_job else 0.0,
        )
        scored.append((float(result["score"]), job, result))

    scored.sort(key=lambda item: item[0], reverse=True)
    top = scored[:limit]

    correlation_id = str(uuid4())
    task = TaskRun(
        task_name="run_matching_agent",
        queue="default",
        status=TaskStatus.queued,
        payload={"resume_id": str(resume.id), "count": len(top)},
        user_id=user.id,
        correlation_id=correlation_id,
        started_at=datetime.now(timezone.utc),
        finished_at=None,
        attempts=1,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    for _score, job, result in top:
        stmt = pg_insert(Match).values(
            user_id=user.id,
            job_id=job.id,
            resume_id=resume.id,
            score=result["score"],
            semantic_score=result["semantic_score"],
            skill_score=result["skill_score"],
            experience_score=result["experience_score"],
            location_score=result["location_score"],
            seniority_score=result["seniority_score"],
            recency_score=result["recency_score"],
            llm_score=result["llm_score"],
            rationale=result["rationale"],
            missing_skills=result["missing_skills"],
            model_version=MODEL_VERSION,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_id", "job_id"],
            set_={
                "resume_id": resume.id,
                "score": result["score"],
                "semantic_score": result["semantic_score"],
                "skill_score": result["skill_score"],
                "experience_score": result["experience_score"],
                "location_score": result["location_score"],
                "seniority_score": result["seniority_score"],
                "recency_score": result["recency_score"],
                "llm_score": result["llm_score"],
                "rationale": result["rationale"],
                "missing_skills": result["missing_skills"],
                "model_version": MODEL_VERSION,
                "updated_at": datetime.now(timezone.utc),
            },
        )
        await db.execute(stmt)

    await db.commit()

    top_score = top[0][0] if top else 0.0
    await publish_notification(
        db,
        user_id=str(user.id),
        type="matches.ready",
        title="Matches updated",
        body=f"Found {len(top)} matching jobs. Top fit: {round(top_score)}%.",
        payload={"count": len(top), "top_score": top_score, "task_id": str(task.id)},
    )
    return {"task_id": str(task.id), "count": len(top), "top_score": top_score}


async def list_matches(
    db: AsyncSession,
    user: User,
    *,
    min_score: float | None = None,
    status: str | None = None,
    sort: str = "score",
    limit: int = 20,
    cursor: str | None = None,
) -> MatchPageOut:
    limit = max(1, min(limit, 100))
    stmt = (
        select(Match, Job)
        .join(Job, Match.job_id == Job.id)
        .where(Match.user_id == user.id)
        .options(selectinload(Job.company))
    )
    if min_score is not None:
        stmt = stmt.where(Match.score >= min_score)
    if status:
        try:
            stmt = stmt.where(Match.status == MatchStatus(status))
        except ValueError:
            pass

    cursor_data = _decode_cursor(cursor)
    if cursor_data.get("score") is not None:
        stmt = stmt.where(Match.score < float(cursor_data["score"]))

    stmt = stmt.order_by(Match.score.desc(), Match.created_at.desc()).limit(limit + 1)
    rows = (await db.execute(stmt)).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    items = [_match_out(match, job) for match, job in page_rows]

    next_cursor = None
    if has_more and page_rows:
        next_cursor = _encode_cursor({"score": float(page_rows[-1][0].score)})
    return MatchPageOut(items=items, next_cursor=next_cursor, has_more=has_more)


async def get_skill_gaps(
    db: AsyncSession,
    user: User,
    *,
    min_score: float | None = None,
    limit: int = 10,
    match_limit: int = 100,
) -> SkillGapsOut:
    """Aggregate missing skills across the user's top matches (dismissed excluded)."""
    stmt = (
        select(Match)
        .where(Match.user_id == user.id, Match.status != MatchStatus.dismissed)
        .order_by(Match.score.desc())
        .limit(max(1, min(match_limit, 500)))
    )
    if min_score is not None:
        stmt = stmt.where(Match.score >= min_score)
    matches = list((await db.scalars(stmt)).all())
    counts: dict[str, int] = {}
    for match in matches:
        for skill in match.missing_skills or []:
            name = str(skill).strip()
            if name:
                counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return SkillGapsOut(
        items=[SkillGapOut(skill=name, count=count) for name, count in ranked[:limit]],
        matches_considered=len(matches),
    )


async def get_match(db: AsyncSession, user: User, match_id: str) -> MatchOut:
    row = (
        await db.execute(
            select(Match, Job)
            .join(Job, Match.job_id == Job.id)
            .where(Match.id == match_id, Match.user_id == user.id)
            .options(selectinload(Job.company))
        )
    ).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Match not found.")
    match, job = row
    return _match_out(match, job)


async def set_feedback(db: AsyncSession, user: User, match_id: str, action: str) -> None:
    match = await db.get(Match, match_id)
    if match is None or str(match.user_id) != str(user.id):
        raise ApiError(404, "NOT_FOUND", "Match not found.")
    mapping = {
        "viewed": MatchStatus.viewed,
        "saved": MatchStatus.saved,
        "dismissed": MatchStatus.dismissed,
        "applied": MatchStatus.applied,
    }
    if action not in mapping:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid feedback action: {action}")
    match.status = mapping[action]
    job = await db.get(Job, match.job_id)
    if job is not None:
        company_name = None
        if job.company_id:
            company = await db.get(Company, job.company_id)
            company_name = company.name if company else None
        await record_preference_signal(db, user, job, action, company_name=company_name)
    await db.commit()


async def _notify(db: AsyncSession, user_id: str, **kwargs: Any) -> None:
    await publish_notification(db, user_id=user_id, **kwargs)


# Re-export for router convenience.
__all__ = ["get_match", "list_matches", "run_matching", "set_feedback"]
