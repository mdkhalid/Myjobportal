from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import Generation, GenStatus, GenType, Job, Resume, User
from app.integrations.pdf import RESUME_STYLES, normalize_style, render_pdf_bytes
from app.integrations.storage import get_storage
from app.modules.feature_flags.service import get_environment_flag
from app.modules.generation.tailor import tailor_resume
from app.modules.generation.validator import validate_tailored
from app.modules.notifications.service import publish_notification
from app.modules.usage.service import enforce_generation_quota

PROMPT_VERSION = "tailor-v1-deterministic"
PROMPT_VARIANT_VERSION = "tailor-v2-variant"


def _idempotency_key(
    resume_id: str,
    job_id: str,
    gen_type: str,
    style: str = "classic",
    *,
    prompt_version: str = PROMPT_VERSION,
) -> str:
    raw = f"{resume_id}|{job_id}|{gen_type}|{style}|{prompt_version}"
    return hashlib.sha256(raw.encode()).hexdigest()[:64]


async def _owned_generation(db: AsyncSession, user_id: str, generation_id: str) -> Generation:
    generation = await db.get(Generation, generation_id)
    if generation is None or str(generation.user_id) != user_id:
        raise ApiError(404, "NOT_FOUND", "Generation not found.")
    return generation


async def request_generation(
    db: AsyncSession,
    user: User,
    *,
    job_id: str,
    resume_id: str,
    gen_type: str = "tailored_resume",
    style: str = "classic",
) -> Generation:
    try:
        parsed_style = normalize_style(style)
    except ValueError as exc:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Invalid resume style: {style!r} (expected one of {', '.join(RESUME_STYLES)})",
        ) from exc
    try:
        parsed_type = GenType(gen_type)
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid generation type: {gen_type}") from exc

    job = await db.get(Job, job_id)
    if job is None:
        raise ApiError(404, "NOT_FOUND", "Job not found.")
    resume = await db.get(Resume, resume_id)
    if resume is None or str(resume.user_id) != str(user.id):
        raise ApiError(404, "NOT_FOUND", "Resume not found.")
    if not isinstance(resume.parsed_json, dict):
        raise ApiError(422, "VALIDATION_ERROR", "Resume has not been parsed yet.")

    use_prompt_variant = await get_environment_flag(db, "prompt_variants")
    prompt_version = PROMPT_VARIANT_VERSION if use_prompt_variant else PROMPT_VERSION
    key = _idempotency_key(
        str(resume.id),
        str(job.id),
        gen_type,
        parsed_style,
        prompt_version=prompt_version,
    )
    existing = await db.scalar(select(Generation).where(Generation.idempotency_key == key))
    if existing is not None and existing.status == GenStatus.succeeded:
        return existing

    if existing is None:
        await enforce_generation_quota(db, user)

    generation = existing or Generation(
        user_id=user.id,
        job_id=job.id,
        resume_id=resume.id,
        type=parsed_type,
        status=GenStatus.queued,
        style=parsed_style,
        prompt_version=prompt_version,
        idempotency_key=key,
    )
    if existing is None:
        db.add(generation)
        await db.flush()
    else:
        generation.status = GenStatus.queued
        generation.style = parsed_style
        generation.prompt_version = prompt_version
        generation.error = None

    generation.status = GenStatus.running
    await db.flush()

    parsed_json = resume.parsed_json
    master: dict[str, Any] = dict(parsed_json) if isinstance(parsed_json, dict) else {}
    if parsed_type == GenType.tailored_resume:
        output: dict[str, Any] = tailor_resume(master, job.title, job.description)
    else:
        contact_raw = master.get("contact") or {}
        contact: dict[str, Any] = contact_raw if isinstance(contact_raw, dict) else {}
        skills_raw = master.get("skills") or []
        skills_list: list[Any] = list(skills_raw) if isinstance(skills_raw, list) else []
        skill_text = ", ".join(str(s) for s in skills_list[:5])
        candidate_name = str(contact.get("name") or "Candidate")
        if use_prompt_variant:
            summary = (
                f"Dear Hiring Team,\n\nI am writing to express my interest in the "
                f"{job.title} role. My background spans {skill_text}. I would welcome "
                "the opportunity to discuss how I can contribute to your team.\n\n"
                f"{candidate_name}"
            )
        else:
            summary = (
                f"Dear Hiring Team,\n\nI am applying for the {job.title} role. "
                f"My background includes {skill_text}. "
                f"I would welcome the opportunity to discuss how my experience fits your team.\n\n"
                f"{candidate_name}"
            )
        output = {
            "contact": contact,
            "summary": summary,
            "skills": skills_list,
        }

    # Optional LLM prose rewrite (headline/summary only); the factuality
    # validator below still gates the final output fail-closed.
    if parsed_type == GenType.tailored_resume:
        from app.modules.generation.llm_tailor import (
            TAILOR_PROMPT_VERSION,
            llm_rewrite_summary,
        )

        output, llm_result = await llm_rewrite_summary(
            master, output, job_title=job.title, job_description=job.description
        )
        if llm_result is not None:
            generation.prompt_version = f"{prompt_version}+{TAILOR_PROMPT_VERSION}"
            generation.model = llm_result.model
            generation.provider = llm_result.provider
            generation.tokens_in = llm_result.tokens_in
            generation.tokens_out = llm_result.tokens_out

    validation = validate_tailored(master, output, job_title=job.title)
    generation.validation = validation
    if not validation.get("passed"):
        generation.status = GenStatus.failed
        generation.error = "; ".join(str(v) for v in (validation.get("violations") or []))
        generation.completed_at = datetime.now(timezone.utc)
        await db.commit()
        await publish_notification(
            db,
            user_id=str(user.id),
            type="generation.failed",
            title="Resume generation failed validation",
            body="We could not verify every claim. Please review your master resume.",
            payload={"generation_id": str(generation.id)},
        )
        return generation

    pdf_bytes = render_pdf_bytes(output, style=parsed_style)
    file_key = f"users/{user.id}/generations/{generation.id}/resume.pdf"
    storage = get_storage()
    await storage.put(file_key, pdf_bytes)

    generation.output_json = output
    generation.pdf_key = file_key
    generation.status = GenStatus.succeeded
    generation.completed_at = datetime.now(timezone.utc)
    generation.model = "deterministic-v1"
    generation.provider = "local"
    await db.commit()
    await db.refresh(generation)

    await publish_notification(
        db,
        user_id=str(user.id),
        type="generation.succeeded",
        title="Your tailored resume is ready",
        body="Preview and download your job-specific resume.",
        payload={"generation_id": str(generation.id), "job_id": str(job.id), "pdf_available": True},
    )
    return generation


async def get_generation(db: AsyncSession, user_id: str, generation_id: str) -> Generation:
    return await _owned_generation(db, user_id, generation_id)


async def list_generations(
    db: AsyncSession,
    user_id: str,
    *,
    job_id: str | None = None,
    limit: int = 20,
) -> list[Generation]:
    stmt = (
        select(Generation)
        .where(Generation.user_id == user_id)
        .order_by(Generation.created_at.desc())
    )
    if job_id:
        stmt = stmt.where(Generation.job_id == job_id)
    return list((await db.scalars(stmt.limit(limit))).all())


async def diff_for_generation(db: AsyncSession, user_id: str, generation_id: str) -> dict[str, Any]:
    generation = await _owned_generation(db, user_id, generation_id)
    resume = await db.get(Resume, generation.resume_id)
    master = dict(resume.parsed_json) if resume and isinstance(resume.parsed_json, dict) else {}
    tailored = generation.output_json if isinstance(generation.output_json, dict) else {}

    sections: list[dict[str, Any]] = []
    for section in ("summary", "skills", "experience"):
        before = master.get(section)
        after = tailored.get(section)
        if before != after:
            sections.append({"name": section, "before": before, "after": after})
    return {"generation_id": str(generation.id), "sections": sections}
