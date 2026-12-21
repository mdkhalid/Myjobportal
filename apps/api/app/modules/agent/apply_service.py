"""Apply attempts: pre-submit checklist, dry-run filling, human handoff.

Real runs execute through the browser worker driver only when every gate
passes: feature flag + driver installed, adapter allowlisted **and**
ToS-reviewed, ``auto_apply`` consent, generated PDF, no duplicate. Until
then attempts never fake a submission: dry runs fill deterministically and
stop; real runs without a configured worker park at ``awaiting_user`` with
an explicit ``browser_worker_not_configured`` block. A driver outcome only
counts as submitted with an explicit confirmation hash in the evidence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ApiError
from app.db.models import (
    Application,
    ApplicationEvent,
    ApplyAttempt,
    ApplyStage,
    AppMethod,
    AppStatus,
    Batch,
    BatchItem,
    Company,
    Generation,
    GenStatus,
    Job,
    Match,
    MatchStatus,
    PortalAdapter,
    Resume,
    User,
)
from app.integrations.browser.driver import (
    BrowserDriver,
    BrowserGuardError,
    BrowserUnavailableError,
    DriverResult,
    get_browser_driver,
)
from app.integrations.browser.session import SessionBrowserDriver, get_live_view_manager
from app.integrations.storage import get_storage
from app.modules.agent.schemas import ApplyAttemptOut
from app.modules.batches.service import _publish, _recount
from app.modules.feature_flags.service import get_environment_flag
from app.modules.memory.preferences import record_preference_signal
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
from app.modules.portals.service import (
    has_consent,
    load_portal_session,
    normalize_domain,
    require_enabled_adapter,
    save_portal_session,
)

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
    driver_configured: bool = False,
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

    # Always-visible kill switch: a killed application blocks unattended
    # apply (dry runs too), until the user explicitly re-activates it.
    killed = app_status == AppStatus.killed.value
    checks["application_not_killed"] = not killed
    if killed:
        violations.append("application_killed")

    allowlisted = adapter is not None and adapter.status == "active"
    checks["adapter_allowlisted"] = allowlisted
    if not allowlisted:
        violations.append("portal_not_allowlisted")

    checks["batch_active"] = str(getattr(batch.status, "value", batch.status)) != "cancelled"
    if not checks["batch_active"]:
        violations.append("batch_cancelled")

    auto_apply_enabled = await get_environment_flag(db, "auto_apply")
    checks["auto_apply_enabled"] = True if dry_run else auto_apply_enabled
    if not dry_run and not auto_apply_enabled:
        violations.append("auto_apply_disabled")

    if dry_run:
        checks["auto_apply_consent"] = True
        checks["adapter_tos_reviewed"] = True
        checks["browser_worker_configured"] = True
    elif adapter is not None:
        checks["auto_apply_consent"] = await has_consent(
            db, str(user.id), "auto_apply", str(adapter.id)
        )
        if not checks["auto_apply_consent"]:
            violations.append("auto_apply_consent_required")
        # Real navigation/submission requires a documented ToS/legal review;
        # seeded pilot adapters record `not_recorded` and stay dry-run only.
        tos_status = str(dict(adapter.config or {}).get("tos_review_status") or "")
        checks["adapter_tos_reviewed"] = tos_status == "reviewed"
        if not checks["adapter_tos_reviewed"]:
            violations.append("adapter_tos_not_reviewed")
        checks["browser_worker_configured"] = driver_configured
    else:
        checks["auto_apply_consent"] = False
        checks["adapter_tos_reviewed"] = False
        checks["browser_worker_configured"] = driver_configured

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


async def _store_screenshot(user: User, attempt: ApplyAttempt, result: DriverResult) -> str | None:
    """Persist driver screenshot evidence; never fail a real submission on it."""
    if not result.screenshot:
        return None
    key = f"users/{user.id}/apply-evidence/{attempt.id}.png"
    try:
        await get_storage().put(key, result.screenshot)
        return key
    except Exception:
        return None


async def _record_submitted_effects(
    db: AsyncSession, user: User, item: BatchItem, job: Job, attempt: ApplyAttempt
) -> None:
    """Create/update the tracker application and match state after a confirmed submit."""
    application = await db.scalar(
        select(Application)
        .where(Application.user_id == user.id, Application.job_id == job.id)
        .order_by(Application.created_at.desc())
    )
    now = datetime.now(timezone.utc)
    if application is None:
        application = Application(
            id=str(uuid4()),
            user_id=str(user.id),
            job_id=str(job.id),
            resume_id=str(item.resume_id) if item.resume_id else None,
            generation_id=str(item.generation_id) if item.generation_id else None,
            status=AppStatus.submitted,
            method=AppMethod.auto,
            applied_at=now,
        )
        db.add(application)
        await db.flush()
    else:
        application.status = AppStatus.submitted
        application.method = AppMethod.auto
        application.applied_at = now
    item.application_id = str(application.id)
    db.add(
        ApplicationEvent(
            application_id=str(application.id),
            type="submitted",
            payload={
                "attempt_id": str(attempt.id),
                "method": "auto",
                "confirmation_hash": dict(attempt.evidence or {}).get("confirmation_hash"),
            },
        )
    )

    match = await db.scalar(
        select(Match).where(Match.user_id == user.id, Match.job_id == job.id)
    )
    if match is not None:
        match.status = MatchStatus.applied
    company_name = None
    if job.company_id:
        company = await db.get(Company, job.company_id)
        company_name = company.name if company else None
    await record_preference_signal(db, user, job, "applied", company_name=company_name)
    await db.flush()


async def _fill_and_stage(
    db: AsyncSession,
    user: User,
    batch: Batch,
    item: BatchItem,
    attempt: ApplyAttempt,
    *,
    dry_run: bool,
    driver: BrowserDriver | None = None,
) -> None:
    """Fill fields, optionally execute via the browser driver. Commits."""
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
    elif driver is None:
        # Never fake a submission: without a configured worker, park explicitly.
        attempt.stage = ApplyStage.awaiting_user
        attempt.error = "browser_worker_not_configured"
        evidence["submission_blocked"] = "browser_worker_not_configured"
        evidence["submitted"] = False
        item.stage = ApplyStage.awaiting_user
        item.message = "Browser worker is not configured; submission blocked"
    else:
        job = await db.get(Job, str(item.job_id))
        assert job is not None
        domain = str(evidence.get("domain") or normalize_domain(job.apply_url))
        result: DriverResult | None = None
        storage_state: dict[str, Any] | None = None
        adapter_id = str(attempt.adapter_id) if attempt.adapter_id else None
        attempt_id = str(attempt.id)
        batch_id = str(batch.id)
        item_id = str(item.id)
        if adapter_id:
            try:
                storage_state = await load_portal_session(
                    db,
                    user_id=str(user.id),
                    adapter_id=adapter_id,
                    attempt_id=attempt_id,
                )
            except ApiError as exc:
                # Vault/session failures must fail closed (never fake submit).
                attempt.stage = ApplyStage.awaiting_user
                attempt.error = "portal_session_unavailable"
                evidence["submission_blocked"] = "portal_session_unavailable"
                evidence["vault_error"] = exc.code
                evidence["submitted"] = False
                item.stage = ApplyStage.awaiting_user
                item.message = "Stored portal session could not be loaded; submission blocked"
                attempt.evidence = dict(evidence)
                _recount(batch)
                await db.commit()
                await _publish(
                    str(user.id),
                    "batch.item_progress",
                    {
                        "batch_id": batch_id,
                        "item_id": item_id,
                        "job_id": str(item.job_id),
                        "stage": _stage_value(item.stage),
                        "message": item.message or "",
                    },
                )
                return
            # load_portal_session commits (last_used_at/purge); refresh expired ORM state.
            refreshed_attempt = await db.get(ApplyAttempt, attempt_id)
            if refreshed_attempt is not None:
                attempt = refreshed_attempt
                evidence = _evidence(attempt)
            refreshed_batch = await db.get(Batch, batch_id)
            if refreshed_batch is not None:
                batch = refreshed_batch
            refreshed_item = await db.get(BatchItem, item_id)
            if refreshed_item is not None:
                item = refreshed_item
            refreshed_job = await db.get(Job, str(item.job_id))
            if refreshed_job is not None:
                job = refreshed_job
        evidence["session_reused"] = bool(storage_state)
        try:
            result = await driver.run_apply(
                url=job.apply_url,
                domain=domain,
                fields=fields,
                submit=True,
                storage_state=storage_state,
            )
        except BrowserUnavailableError:
            attempt.stage = ApplyStage.awaiting_user
            attempt.error = "browser_worker_not_configured"
            evidence["submission_blocked"] = "browser_worker_not_configured"
            evidence["submitted"] = False
            item.stage = ApplyStage.awaiting_user
            item.message = "Browser worker is not configured; submission blocked"
        except BrowserGuardError:
            attempt.stage = ApplyStage.failed
            attempt.error = "browser_guard_blocked"
            evidence["submitted"] = False
            item.stage = ApplyStage.failed
            item.message = "Browser navigation blocked by allowlist guard"
            item.error = "browser_guard_blocked"

        if result is not None:
            screenshot_key = await _store_screenshot(user, attempt, result)
            evidence["browser"] = {
                "outcome": result.outcome,
                "reason": result.reason,
                "blocker": result.blocker,
                "confirmation_hash": result.confirmation_hash,
                "final_url": result.final_url,
                "steps": list(result.steps),
                "filled_fields": list(result.filled_fields),
                "screenshot_key": screenshot_key,
                "session_reused": bool(storage_state),
            }
            # Persist refreshed session state (cookies/storage) through the vault.
            if adapter_id and isinstance(result.storage_state, dict):
                try:
                    await save_portal_session(
                        db,
                        user,
                        adapter_id,
                        session_data=result.storage_state,
                    )
                    session_saved = True
                except ApiError:
                    # Never fail a confirmed submission because session capture failed.
                    session_saved = False
                # save_portal_session commits; refresh ORM objects before continuing.
                refreshed_attempt = await db.get(ApplyAttempt, attempt_id)
                if refreshed_attempt is not None:
                    attempt = refreshed_attempt
                    evidence = _evidence(attempt)
                refreshed_batch = await db.get(Batch, batch_id)
                if refreshed_batch is not None:
                    batch = refreshed_batch
                refreshed_item = await db.get(BatchItem, item_id)
                if refreshed_item is not None:
                    item = refreshed_item
                evidence["session_saved"] = session_saved
                # restore browser evidence fields on the refreshed evidence dict
                evidence["browser"] = {
                    "outcome": result.outcome,
                    "reason": result.reason,
                    "blocker": result.blocker,
                    "confirmation_hash": result.confirmation_hash,
                    "final_url": result.final_url,
                    "steps": list(result.steps),
                    "filled_fields": list(result.filled_fields),
                    "screenshot_key": screenshot_key,
                    "session_reused": bool(storage_state),
                }
            if screenshot_key:
                attempt.browser_ref = screenshot_key
            if result.outcome == "submitted":
                evidence["submitted"] = True
                evidence["confirmation_hash"] = result.confirmation_hash
                attempt.evidence = dict(evidence)
                await _record_submitted_effects(db, user, item, job, attempt)
                attempt.stage = ApplyStage.submitted
                attempt.error = None
                item.stage = ApplyStage.submitted
                item.message = "Submitted — confirmation recorded"
                item.error = None
            elif result.outcome == "awaiting_user":
                evidence["submitted"] = False
                attempt.stage = ApplyStage.awaiting_user
                attempt.error = None
                item.stage = ApplyStage.awaiting_user
                item.message = f"Waiting for you in the browser: {result.blocker or result.reason}"
            else:
                evidence["submitted"] = False
                attempt.stage = ApplyStage.failed
                attempt.error = result.reason or "browser_apply_failed"
                item.stage = ApplyStage.failed
                item.error = attempt.error
                item.message = (
                    "Submitted but no confirmation detected — needs review"
                    if result.reason == "confirmation_not_detected"
                    else "Browser apply failed"
                )
    attempt.evidence = dict(evidence)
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
    raw_browser = evidence.get("browser")
    browser_evidence: dict[str, Any] = raw_browser if isinstance(raw_browser, dict) else {}
    if _stage_value(attempt.stage) == "awaiting_user" and browser_evidence.get("blocker"):
        await _publish(
            str(user.id),
            "batch.handoff_required",
            {
                "batch_id": str(batch.id),
                "item_id": str(item.id),
                "reason": str(browser_evidence["blocker"]),
                "unknown_fields": [],
            },
        )


def _resolve_driver(attempt_id: str | None, injected: BrowserDriver | None) -> BrowserDriver | None:
    """Injected driver wins; then a live-view session for this attempt; then the worker."""
    if injected is not None:
        return injected
    if attempt_id:
        manager = get_live_view_manager()
        if manager is not None and manager.peek(attempt_id) is not None:
            return SessionBrowserDriver(manager, attempt_id)
    return get_browser_driver()


async def start_apply(
    db: AsyncSession,
    user: User,
    *,
    batch_id: str,
    item_id: str,
    dry_run: bool = True,
    driver: BrowserDriver | None = None,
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

    resolved_driver = _resolve_driver(str(attempt.id) if attempt is not None else None, driver)
    checks, violations = await _checklist(
        db,
        user,
        batch,
        item,
        job,
        adapter,
        dry_run=dry_run,
        driver_configured=resolved_driver is not None,
    )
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
    await _fill_and_stage(
        db, user, batch, item, attempt, dry_run=dry_run, driver=resolved_driver
    )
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
    driver: BrowserDriver | None = None,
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
    resolved_driver = _resolve_driver(str(attempt.id), driver)
    await _fill_and_stage(
        db, user, batch, item, attempt, dry_run=dry_run, driver=resolved_driver
    )
    fresh = await db.scalar(select(ApplyAttempt).where(ApplyAttempt.id == attempt.id))
    return _attempt_out(fresh)  # type: ignore[arg-type]


async def get_attempt(db: AsyncSession, user: User, attempt_id: str) -> ApplyAttemptOut:
    attempt = await db.scalar(
        select(ApplyAttempt).where(ApplyAttempt.id == attempt_id, ApplyAttempt.user_id == user.id)
    )
    if attempt is None:
        raise ApiError(404, "NOT_FOUND", "Apply attempt not found.")
    return _attempt_out(attempt)
