"""Apply attempts: pre-submit checklist, dry-run filling, human handoff.

No browser worker is wired in this environment, so attempts never fake a
submission: dry runs fill deterministically and stop; real runs with
complete fields still stop at ``awaiting_user`` with an explicit
``browser_worker_not_configured`` block. Live submission lands with the
browser worker slice behind the same checklist/idempotency/evidence.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ApiError
from app.db.models import (
    Application,
    ApplyAttempt,
    ApplyStage,
    Batch,
    BatchItem,
    Generation,
    GenStatus,
    Job,
    PortalAdapter,
    Resume,
    User,
)
from app.modules.agent.schemas import ApplyAttemptOut
from app.modules.batches.service import _publish, _recount
from app.modules.memory.service import (
    confirm_answer,
    create_answer,
    get_confirmed_facts,
    get_reusable_answer,
)
from app.modules.portals.adapters import (
    FIELD_QUESTIONS,
    canonical_fields_from_facts,
    missing_required,
)
from app.modules.portals.service import has_consent, normalize_domain, require_enabled_adapter

SENSITIVE_FIELD_HINTS = ("otp", "password", "passwd", "captcha", "secret", "token")
SUBMITTED_APP_STATUSES = {"submitted", "interview", "offer"}


def _stage_value(stage: object) -> str:
    return stage.value if isinstance(stage, ApplyStage) else str(stage)


def _evidence(attempt: ApplyAttempt) -> dict[str, Any]:
    return dict(attempt.evidence or {})


def _attempt_out(attempt: ApplyAttempt) -> ApplyAttemptOut:
    evidence = _evidence(attempt)
    return ApplyAttemptOut(
        id=str(attempt.id),
        job_id=str(attempt.job_id),
        batch_item_id=str(attempt.batch_item_id) if attempt.batch_item_id else None,
        adapter_id=str(attempt.adapter_id) if attempt.adapter_id else None,
        resume_version=int(attempt.resume_version),
        stage=_stage_value(attempt.stage),
        dry_run=bool(evidence.get("dry_run", True)),
        evidence=evidence,
        error=attempt.error,
        created_at=attempt.created_at.isoformat() if attempt.created_at else None,
        updated_at=attempt.updated_at.isoformat() if attempt.updated_at else None,
    )


async def _owned_item(
    db: AsyncSession, user: User, batch_id: str, item_id: str
) -> tuple[Batch, BatchItem]:
    batch = await db.scalar(
        select(Batch)
        .where(Batch.id == batch_id, Batch.user_id == user.id)
        .options(selectinload(Batch.items))
    )
    if batch is None:
        raise ApiError(404, "NOT_FOUND", "Batch not found.")
    item = next((i for i in batch.items if str(i.id) == item_id), None)
    if item is None:
        raise ApiError(404, "NOT_FOUND", "Batch item not found.")
    return batch, item


async def _attempt_for_item(db: AsyncSession, user: User, item_id: str) -> ApplyAttempt | None:
    return await db.scalar(
        select(ApplyAttempt).where(
            ApplyAttempt.user_id == user.id, ApplyAttempt.batch_item_id == item_id
        )
    )


async def _checklist(
    db: AsyncSession,
    user: User,
    batch: Batch,
    item: BatchItem,
    job: Job,
    adapter: PortalAdapter | None,
    *,
    dry_run: bool,
) -> tuple[dict[str, Any], list[str]]:
    checks: dict[str, Any] = {}
    violations: list[str] = []

    generation = None
    if item.generation_id:
        generation = await db.get(Generation, str(item.generation_id))
    generated_ok = bool(
        generation
        and str(generation.user_id) == str(user.id)
        and str(generation.job_id) == str(item.job_id)
        and generation.status == GenStatus.succeeded
    )
    checks["resume_generated"] = generated_ok
    if not generated_ok:
        violations.append("resume_not_generated")

    pdf_ok = bool(generation and generation.pdf_key)
    checks["pdf_available"] = pdf_ok
    if generated_ok and not pdf_ok:
        violations.append("resume_pdf_missing")

    application = await db.scalar(
        select(Application).where(Application.user_id == user.id, Application.job_id == item.job_id)
    )
    app_status = (
        application.status.value
        if application and hasattr(application.status, "value")
        else (str(application.status) if application else None)
    )
    already_applied = app_status in SUBMITTED_APP_STATUSES
    checks["no_duplicate_submission"] = not already_applied
    if already_applied:
        violations.append("already_applied")

    allowlisted = adapter is not None and adapter.status == "active"
    checks["adapter_allowlisted"] = allowlisted
    if not allowlisted:
        violations.append("portal_not_allowlisted")

    checks["batch_active"] = str(getattr(batch.status, "value", batch.status)) != "cancelled"
    if not checks["batch_active"]:
        violations.append("batch_cancelled")

    if dry_run:
        checks["auto_apply_consent"] = True
    elif adapter is not None:
        checks["auto_apply_consent"] = await has_consent(
            db, str(user.id), "auto_apply", str(adapter.id)
        )
        if not checks["auto_apply_consent"]:
            violations.append("auto_apply_consent_required")
    else:
        checks["auto_apply_consent"] = False

    return checks, violations


async def _build_fields(
    db: AsyncSession, user: User, evidence: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    facts = await get_confirmed_facts(db, str(user.id))
    fields, _ = canonical_fields_from_facts(
        [{"fact_key": fact.fact_key, "value": fact.value} for fact in facts]
    )

    handoff_answers = evidence.get("handoff_answers") or {}
    if isinstance(handoff_answers, dict):
        for field, value in handoff_answers.items():
            if field not in fields and value not in (None, ""):
                fields[field] = {"value": value, "source": "handoff"}

    for field in missing_required(fields):
        question = FIELD_QUESTIONS.get(field)
        if not question:
            continue
        answer = await get_reusable_answer(db, str(user.id), question)
        if answer is not None:
            fields[field] = {"value": answer.answer, "source": "answer_bank"}

    return fields, missing_required(fields)


async def _fill_and_stage(
    db: AsyncSession,
    user: User,
    batch: Batch,
    item: BatchItem,
    attempt: ApplyAttempt,
    *,
    dry_run: bool,
) -> None:
    """Fill fields and park the attempt at the correct stage. Commits."""
    evidence = _evidence(attempt)
    fields, unknown = await _build_fields(db, user, evidence)
    evidence["fields"] = fields
    evidence["unknown_fields"] = unknown
    evidence["dry_run"] = dry_run
    attempt.evidence = evidence

    if unknown:
        attempt.stage = ApplyStage.awaiting_user
        attempt.error = None
        item.stage = ApplyStage.awaiting_user
        item.message = f"Waiting for you: {', '.join(unknown)}"
    elif dry_run:
        attempt.stage = ApplyStage.filling
        attempt.error = None
        evidence["submitted"] = False
        evidence["dry_run_complete"] = True
        item.stage = ApplyStage.filling
        item.message = "Dry run complete — fields filled, not submitted"
    else:
        # Never fake a submission: the browser worker is not wired yet.
        attempt.stage = ApplyStage.awaiting_user
        attempt.error = "browser_worker_not_configured"
        evidence["submission_blocked"] = "browser_worker_not_configured"
        item.stage = ApplyStage.awaiting_user
        item.message = "Browser worker is not configured; submission blocked"
    _recount(batch)
    await db.commit()
    await _publish(
        str(user.id),
        "batch.item_progress",
        {
            "batch_id": str(batch.id),
            "item_id": str(item.id),
            "job_id": str(item.job_id),
            "stage": _stage_value(item.stage),
            "message": item.message or "",
        },
    )
    if _stage_value(attempt.stage) == "awaiting_user" and unknown:
        await _publish(
            str(user.id),
            "batch.handoff_required",
            {
                "batch_id": str(batch.id),
                "item_id": str(item.id),
                "reason": "unknown_fields",
                "unknown_fields": unknown,
            },
        )


async def start_apply(
    db: AsyncSession,
    user: User,
    *,
    batch_id: str,
    item_id: str,
    dry_run: bool = True,
) -> ApplyAttemptOut:
    batch, item = await _owned_item(db, user, batch_id, item_id)
    if not item.resume_id:
        raise ApiError(422, "VALIDATION_ERROR", "Generate a resume before applying.")
    resume = await db.get(Resume, str(item.resume_id))
    if resume is None:
        raise ApiError(422, "VALIDATION_ERROR", "Generate a resume before applying.")
    job = await db.get(Job, str(item.job_id))
    if job is None:
        raise ApiError(404, "NOT_FOUND", "Job not found.")

    domain = normalize_domain(job.apply_url)
    try:
        adapter: PortalAdapter | None = await require_enabled_adapter(db, domain)
    except ApiError:
        adapter = None

    resume_version = int(resume.version or 1)
    attempt = await db.scalar(
        select(ApplyAttempt).where(
            ApplyAttempt.user_id == user.id,
            ApplyAttempt.job_id == item.job_id,
            ApplyAttempt.resume_version == resume_version,
        )
    )
    if attempt is not None and _stage_value(attempt.stage) == "submitted":
        item.stage = ApplyStage.skipped
        item.message = "Already submitted for this resume version"
        _recount(batch)
        await db.commit()
        attempt = await db.scalar(select(ApplyAttempt).where(ApplyAttempt.id == attempt.id))
        return _attempt_out(attempt)  # type: ignore[arg-type]

    checks, violations = await _checklist(db, user, batch, item, job, adapter, dry_run=dry_run)
    if attempt is None:
        attempt = ApplyAttempt(
            id=str(uuid4()),
            user_id=str(user.id),
            job_id=str(item.job_id),
            batch_item_id=str(item.id),
            adapter_id=str(adapter.id) if adapter else None,
            resume_version=resume_version,
            stage=ApplyStage.preparing,
            evidence={"dry_run": dry_run, "checklist": checks, "violations": violations},
        )
        db.add(attempt)
    attempt.batch_item_id = str(item.id)
    attempt.adapter_id = str(adapter.id) if adapter else attempt.adapter_id
    attempt.evidence = {
        **_evidence(attempt),
        "dry_run": dry_run,
        "checklist": checks,
        "violations": violations,
        "domain": domain,
    }

    if violations:
        attempt.stage = ApplyStage.failed
        attempt.error = "; ".join(violations)
        if violations == ["already_applied"]:
            item.stage = ApplyStage.skipped
            item.message = "Already applied to this job"
        else:
            item.stage = ApplyStage.failed
            item.message = "Apply blocked by pre-submit checklist"
            item.error = "; ".join(violations)
        _recount(batch)
        await db.commit()
        fresh = await db.scalar(select(ApplyAttempt).where(ApplyAttempt.id == attempt.id))
        return _attempt_out(fresh)  # type: ignore[arg-type]

    item.stage = ApplyStage.preparing
    item.message = "Preparing application (dry run)" if dry_run else "Preparing application"
    _recount(batch)
    await db.commit()

    batch, item = await _owned_item(db, user, batch_id, item_id)
    attempt = await db.scalar(select(ApplyAttempt).where(ApplyAttempt.id == attempt.id))
    assert attempt is not None
    await _fill_and_stage(db, user, batch, item, attempt, dry_run=dry_run)
    fresh = await db.scalar(select(ApplyAttempt).where(ApplyAttempt.id == attempt.id))
    return _attempt_out(fresh)  # type: ignore[arg-type]


async def handoff(
    db: AsyncSession,
    user: User,
    *,
    batch_id: str,
    item_id: str,
    answers: dict[str, Any],
    consent_to_reuse_answers: bool = False,
) -> ApplyAttemptOut:
    for field in answers:
        lowered = field.lower()
        if any(hint in lowered for hint in SENSITIVE_FIELD_HINTS):
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Sensitive values (OTP/password/captcha) are entered in the live "
                "view only and are never accepted or stored by this API.",
            )

    batch, item = await _owned_item(db, user, batch_id, item_id)
    attempt = await _attempt_for_item(db, user, item_id)
    if attempt is None:
        raise ApiError(404, "NOT_FOUND", "No apply attempt for this batch item.")
    if _stage_value(attempt.stage) != "awaiting_user":
        raise ApiError(409, "INVALID_STATE", "This item is not waiting for user input.")

    evidence = _evidence(attempt)
    merged: dict[str, Any] = dict(evidence.get("handoff_answers") or {})
    merged.update(answers)
    evidence["handoff_answers"] = merged
    attempt.evidence = evidence
    await db.commit()

    if consent_to_reuse_answers:
        for field, value in answers.items():
            question = FIELD_QUESTIONS.get(field, f"What is your {field.replace('_', ' ')}?")
            created = await create_answer(
                db,
                user,
                question_text=question,
                answer=value,
                answer_type="boolean" if isinstance(value, bool) else "text",
                consent_to_reuse=True,
                source="application_answer",
            )
            await confirm_answer(db, user, created.id)

    batch, item = await _owned_item(db, user, batch_id, item_id)
    attempt = await db.scalar(select(ApplyAttempt).where(ApplyAttempt.id == attempt.id))
    assert attempt is not None
    dry_run = bool(_evidence(attempt).get("dry_run", True))
    await _fill_and_stage(db, user, batch, item, attempt, dry_run=dry_run)
    fresh = await db.scalar(select(ApplyAttempt).where(ApplyAttempt.id == attempt.id))
    return _attempt_out(fresh)  # type: ignore[arg-type]


async def get_attempt(db: AsyncSession, user: User, attempt_id: str) -> ApplyAttemptOut:
    attempt = await db.scalar(
        select(ApplyAttempt).where(ApplyAttempt.id == attempt_id, ApplyAttempt.user_id == user.id)
    )
    if attempt is None:
        raise ApiError(404, "NOT_FOUND", "Apply attempt not found.")
    return _attempt_out(attempt)
