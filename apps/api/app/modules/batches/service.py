"""Batch generation (F-BATCH-01/02/03, F-GEN-09).

Generation-only slice: a batch snapshots a server-resolved selection,
preflights it (expired / already-applied / dismissed / over-limit are
reported, never silently dropped), then generates and validates a tailored
resume per item. One item's failure never stops the batch. Browser apply
stages (preparing/authenticating/filling/submitting) plug in after the
``generated`` stage in a later slice; execution is synchronous-inline like
Phase 1 generation, with per-item SSE events on the user event channel.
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
    ApplyStage,
    Batch,
    BatchItem,
    BatchStatus,
    Generation,
    GenStatus,
    Job,
    Match,
    PortalAdapter,
    User,
)
from app.modules.agent.tools import get_master_resume_tool
from app.modules.batches.preflight import batch_event, quota_shortfalls, run_preflight
from app.modules.batches.schemas import (
    BatchCreateRequest,
    BatchDetailOut,
    BatchItemOut,
    BatchOut,
    ExclusionOut,
    PreflightOut,
    PreflightQuotaOut,
)
from app.modules.feature_flags.service import get_environment_flag
from app.modules.generation.service import request_generation
from app.modules.notifications.service import publish_event
from app.modules.portals.service import has_consent, normalize_domain
from app.modules.usage.service import enforce_daily_batch_cap, get_user_quotas

RUNNING_STAGES = {
    ApplyStage.generating_resume,
    ApplyStage.validating,
    ApplyStage.rendering,
    ApplyStage.preparing,
    ApplyStage.authenticating,
    ApplyStage.filling,
    ApplyStage.submitting,
}
SUCCEEDED_STAGES = {ApplyStage.generated, ApplyStage.submitted}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stage_value(stage: object) -> str:
    return stage.value if isinstance(stage, ApplyStage) else str(stage)


def _status_value(status: object) -> str:
    return status.value if isinstance(status, BatchStatus) else str(status)


async def _publish(user_id: str, event_type: str, payload: dict[str, Any]) -> None:
    event = batch_event(event_type, payload)
    event["id"] = str(uuid4())
    event["created_at"] = _now().isoformat()
    try:
        await publish_event(user_id, event)
    except Exception:
        pass


def _item_out(item: BatchItem) -> BatchItemOut:
    return BatchItemOut(
        id=str(item.id),
        job_id=str(item.job_id),
        stage=_stage_value(item.stage),
        message=item.message,
        attempts=int(item.attempts or 0),
        error=item.error,
        resume_id=str(item.resume_id) if item.resume_id else None,
        generation_id=str(item.generation_id) if item.generation_id else None,
        application_id=str(item.application_id) if item.application_id else None,
        position=int(item.position or 0),
        started_at=item.started_at.isoformat() if item.started_at else None,
        finished_at=item.finished_at.isoformat() if item.finished_at else None,
    )


def _batch_out(batch: Batch) -> BatchOut:
    options = batch.options or {}
    # Normalize options to dict if it's a Pydantic model
    if hasattr(options, "model_dump"):
        options = options.model_dump()
    elif hasattr(options, "dict"):
        options = options.dict()
    return BatchOut(
        id=str(batch.id),
        status=_status_value(batch.status),
        selection=dict(batch.selection or {}),
        options=options,
        total=int(batch.total or 0),
        queued=int(batch.queued or 0),
        running=int(batch.running or 0),
        succeeded=int(batch.succeeded or 0),
        failed=int(batch.failed or 0),
        skipped=int(batch.skipped or 0),
        awaiting_user=int(batch.awaiting_user or 0),
        estimated_cost_usd=batch.estimated_cost_usd,
        created_at=batch.created_at.isoformat() if batch.created_at else None,
        started_at=batch.started_at.isoformat() if batch.started_at else None,
        finished_at=batch.finished_at.isoformat() if batch.finished_at else None,
    )


def _detail_out(batch: Batch, *, preflight: PreflightOut | None = None) -> BatchDetailOut:
    stored = (batch.selection or {}).get("preflight")
    if preflight is None and isinstance(stored, dict):
        preflight = PreflightOut(
            accepted=[str(j) for j in stored.get("accepted", [])],
            exclusions=[
                ExclusionOut(job_id=str(e.get("job_id", "")), reason=str(e.get("reason", "")))
                for e in stored.get("exclusions", [])
                if isinstance(e, dict)
            ],
            total_requested=int(stored.get("total_requested", 0)),
            estimated_cost_usd=float(stored.get("estimated_cost_usd", 0.0)),
            portals=[str(p) for p in stored.get("portals", [])],
            consents_required=[str(c) for c in stored.get("consents_required", [])],
            account_creations_required=[
                str(c) for c in stored.get("account_creations_required", [])
            ],
            quota=PreflightQuotaOut.model_validate(stored["quota"])
            if isinstance(stored.get("quota"), dict)
            else None,
        )
    return BatchDetailOut(
        **_batch_out(batch).model_dump(),
        items=[_item_out(item) for item in batch.items],
        preflight=preflight,
    )


async def _owned_batch(db: AsyncSession, user: User, batch_id: str) -> Batch:
    batch = await db.scalar(
        select(Batch)
        .where(Batch.id == batch_id, Batch.user_id == user.id)
        .options(selectinload(Batch.items))
    )
    if batch is None:
        raise ApiError(404, "NOT_FOUND", "Batch not found.")
    return batch


def _recount(batch: Batch) -> None:
    items = list(batch.items)
    batch.total = len(items)
    batch.queued = sum(1 for i in items if _stage_value(i.stage) == "queued")
    batch.running = sum(1 for i in items if i.stage in RUNNING_STAGES)
    batch.succeeded = sum(1 for i in items if i.stage in SUCCEEDED_STAGES)
    batch.failed = sum(1 for i in items if i.stage == ApplyStage.failed)
    batch.skipped = sum(1 for i in items if i.stage == ApplyStage.skipped)
    batch.awaiting_user = sum(1 for i in items if i.stage == ApplyStage.awaiting_user)


def _counts(batch: Batch) -> dict[str, int]:
    return {
        "queued": int(batch.queued or 0),
        "running": int(batch.running or 0),
        "succeeded": int(batch.succeeded or 0),
        "failed": int(batch.failed or 0),
        "skipped": int(batch.skipped or 0),
        "awaiting_user": int(batch.awaiting_user or 0),
    }


async def _applied_job_ids(db: AsyncSession, user: User) -> set[str]:
    rows = await db.scalars(select(Application.job_id).where(Application.user_id == user.id))
    return {str(r) for r in rows.all()}


def _candidate(job: Job | None, match: Match | None, applied: set[str]) -> dict[str, Any]:
    return {
        "job_id": str(job.id) if job else "",
        "job_exists": job is not None,
        "job_status": job.status.value if job and hasattr(job.status, "value") else "active",
        "match_status": match.status.value
        if match and hasattr(match.status, "value")
        else (str(match.status) if match else None),
        "has_application": str(job.id) in applied if job else False,
    }


async def _portal_preflight(
    db: AsyncSession,
    user: User,
    jobs: list[Job],
    *,
    auto_create_accounts: bool = False,
) -> tuple[list[str], list[str], list[str]]:
    """Return (portals, consents_required, account_creations_required).

    With ``auto_create_accounts=False`` (default) only portal_account +
    auto_apply consents gate listed domains. With it on, adapters that
    support ``create_account`` additionally require the account_creation
    flag and ``auto_create_accounts`` consent — reported separately in
    ``account_creations_required`` so the UI can prompt before start.
    Adapters without the capability cannot create accounts regardless.
    """
    domains = sorted({domain for job in jobs if (domain := normalize_domain(job.apply_url or ""))})
    if not domains:
        return [], [], []
    adapters = {
        str(adapter.domain): adapter
        for adapter in (
            await db.scalars(select(PortalAdapter).where(PortalAdapter.domain.in_(domains)))
        ).all()
    }
    consents_required: list[str] = []
    creations_required: list[str] = []
    creation_flag = (
        await get_environment_flag(db, "account_creation") if auto_create_accounts else False
    )
    for domain in domains:
        adapter = adapters.get(domain)
        if adapter is None or adapter.status != "active":
            continue
        portal_consent = await has_consent(db, str(user.id), "portal_account", str(adapter.id))
        apply_consent = await has_consent(db, str(user.id), "auto_apply", str(adapter.id))
        if not (portal_consent and apply_consent):
            consents_required.append(domain)
        if auto_create_accounts and "create_account" in list(adapter.capabilities or []):
            create_consent = await has_consent(
                db, str(user.id), "auto_create_accounts", str(adapter.id)
            )
            if not creation_flag or not create_consent:
                creations_required.append(domain)
    return domains, consents_required, creations_required


async def create_batch(db: AsyncSession, user: User, payload: BatchCreateRequest) -> BatchDetailOut:
    await enforce_daily_batch_cap(db, user)
    resume = await get_master_resume_tool(db, str(user.id), payload.resume_id)
    applied = await _applied_job_ids(db, user)
    selection = payload.selection

    candidates: list[dict[str, Any]] = []
    if selection.mode == "selected":
        for job_id in selection.job_ids:
            job = await db.get(Job, job_id)
            match = await db.scalar(
                select(Match).where(Match.user_id == user.id, Match.job_id == job_id)
            )
            candidate = _candidate(job, match, applied)
            candidate["job_id"] = job_id
            candidates.append(candidate)
    elif selection.mode == "all":
        stmt = (
            select(Match, Job)
            .join(Job, Match.job_id == Job.id)
            .where(Match.user_id == user.id)
            .order_by(Match.score.desc())
        )
        if selection.min_score is not None:
            stmt = stmt.where(Match.score >= selection.min_score)
        for match, job in (await db.execute(stmt)).all():
            candidates.append(_candidate(job, match, applied))
    else:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid selection mode: {selection.mode}")

    preflight_data = run_preflight(candidates, limit=payload.options.limit)
    accepted: list[str] = preflight_data["accepted"]

    accepted_jobs: list[Job] = []
    if accepted:
        jobs_by_id = {
            str(job.id): job
            for job in (await db.scalars(select(Job).where(Job.id.in_(accepted)))).all()
        }
        accepted_jobs = [jobs_by_id[job_id] for job_id in accepted if job_id in jobs_by_id]
    portals, consents_required, creations_required = await _portal_preflight(
        db,
        user,
        accepted_jobs,
        auto_create_accounts=bool(payload.options.auto_create_accounts),
    )

    quotas = await get_user_quotas(db, user)
    shortfalls = quota_shortfalls(quotas, accepted=len(accepted))
    quota_readout = PreflightQuotaOut(
        quotas=quotas,
        accepted=len(accepted),
        sufficient=not shortfalls,
        shortfalls=shortfalls,
    )
    if shortfalls:
        first_key = next(iter(shortfalls))
        metric = quotas[first_key]
        raise ApiError(
            402,
            "QUOTA_EXCEEDED",
            "Batch preflight quota is insufficient.",
            details={
                "metric": first_key,
                "limit": metric.limit,
                "used": metric.used,
                "remaining": metric.remaining,
                "reset_at": metric.reset_at,
                "accepted": len(accepted),
                "shortfalls": shortfalls,
                "upgrade": (
                    "Reduce the batch size, upgrade your plan, "
                    "or ask an admin for a quota override."
                ),
            },
        )

    snapshot = selection.model_dump()
    snapshot["job_ids"] = accepted
    snapshot["preflight"] = {
        "accepted": accepted,
        "exclusions": preflight_data["exclusions"],
        "total_requested": preflight_data["total_requested"],
        "estimated_cost_usd": preflight_data["estimated_cost_usd"],
        "portals": portals,
        "consents_required": consents_required,
        "account_creations_required": creations_required,
        "quota": quota_readout.model_dump(),
    }

    batch = Batch(
        id=str(uuid4()),
        user_id=str(user.id),
        status=BatchStatus.draft,
        selection=snapshot,
        options=payload.options.model_dump(),
        total=len(accepted),
        queued=len(accepted),
        estimated_cost_usd=float(preflight_data["estimated_cost_usd"]),
    )
    db.add(batch)
    await db.flush()
    for position, job_id in enumerate(accepted):
        db.add(
            BatchItem(
                id=str(uuid4()),
                batch_id=str(batch.id),
                user_id=str(user.id),
                job_id=job_id,
                resume_id=str(resume.id),
                stage=ApplyStage.queued,
                position=position,
            )
        )
    await db.commit()

    created = await _owned_batch(db, user, str(batch.id))
    preflight = PreflightOut(
        accepted=accepted,
        exclusions=[
            ExclusionOut(job_id=str(e["job_id"]), reason=str(e["reason"]))
            for e in preflight_data["exclusions"]
        ],
        total_requested=int(preflight_data["total_requested"]),
        estimated_cost_usd=float(preflight_data["estimated_cost_usd"]),
        portals=portals,
        consents_required=consents_required,
        account_creations_required=creations_required,
        quota=quota_readout,
    )
    return _detail_out(created, preflight=preflight)


async def _run_item(db: AsyncSession, user: User, batch_id: str, item_id: str) -> None:
    batch = await _owned_batch(db, user, batch_id)
    item = next((i for i in batch.items if str(i.id) == item_id), None)
    if item is None or item.stage in (
        ApplyStage.cancelled,
        ApplyStage.generated,
        ApplyStage.submitted,
    ):
        return
    job_id = str(item.job_id)
    resume_id = str(item.resume_id) if item.resume_id else None

    item.stage = ApplyStage.generating_resume
    item.message = "Generating tailored resume"
    item.error = None
    item.attempts = int(item.attempts or 0) + 1
    if item.started_at is None:
        item.started_at = _now()
    if batch.status != BatchStatus.cancelled:
        batch.status = BatchStatus.running
    _recount(batch)
    await db.commit()
    await _publish(
        str(user.id),
        "batch.item_progress",
        {
            "batch_id": batch_id,
            "item_id": item_id,
            "job_id": job_id,
            "stage": "generating_resume",
            "message": "Generating tailored resume",
        },
    )

    error: str | None = None
    generation_id: str | None = None
    try:
        generation = await request_generation(
            db,
            user,
            job_id=job_id,
            resume_id=resume_id or "",
            gen_type="tailored_resume",
            style=str((batch.options or {}).get("style") or "classic"),
        )
        generation_id = str(generation.id)
        if not (generation.status == GenStatus.succeeded):
            error = generation.error or "Generation failed validation."
    except Exception as exc:  # per-item isolation: one failure never stops the batch
        error = str(exc)[:500]

    batch = await _owned_batch(db, user, batch_id)
    item = next(i for i in batch.items if str(i.id) == item_id)
    if _status_value(batch.status) == "cancelled":
        item.stage = ApplyStage.cancelled
        item.message = "Batch cancelled"
    elif error is None:
        item.stage = ApplyStage.generated
        item.message = "Tailored resume generated"
        item.generation_id = generation_id
    else:
        item.stage = ApplyStage.failed
        item.message = "Generation failed"
        item.error = error
        item.generation_id = generation_id
    item.finished_at = _now()
    _recount(batch)
    await db.commit()

    batch = await _owned_batch(db, user, batch_id)
    await _publish(
        str(user.id),
        "batch.item_progress",
        {
            "batch_id": batch_id,
            "item_id": item_id,
            "job_id": job_id,
            "stage": _stage_value(item.stage),
            "message": item.message or "",
        },
    )
    await _publish(str(user.id), "batch.progress", {"batch_id": batch_id, "counts": _counts(batch)})


async def _generate_all(db: AsyncSession, user: User, batch_id: str) -> None:
    batch = await _owned_batch(db, user, batch_id)
    item_ids = [str(i.id) for i in batch.items]
    for item_id in item_ids:
        current = await _owned_batch(db, user, batch_id)
        if _status_value(current.status) == "cancelled":
            break
        item = next((i for i in current.items if str(i.id) == item_id), None)
        if item is not None and item.stage == ApplyStage.queued:
            await _run_item(db, user, batch_id, item_id)

    batch = await _owned_batch(db, user, batch_id)
    if _status_value(batch.status) != "cancelled":
        batch.status = BatchStatus.completed
        batch.finished_at = _now()
        _recount(batch)
        await db.commit()
        batch = await _owned_batch(db, user, batch_id)
    await _publish(
        str(user.id),
        "batch.completed",
        {
            "batch_id": batch_id,
            "counts": _counts(batch),
            "failed_items": [str(i.id) for i in batch.items if i.stage == ApplyStage.failed],
        },
    )


async def start_batch(db: AsyncSession, user: User, batch_id: str) -> BatchDetailOut:
    batch = await _owned_batch(db, user, batch_id)
    status = _status_value(batch.status)
    if status in ("completed", "cancelled", "failed", "running"):
        raise ApiError(409, "INVALID_STATE", f"Cannot start a {status} batch.")
    raw_options: Any = batch.options or {}
    # Normalize options to dict if it's a Pydantic model
    if hasattr(raw_options, "model_dump"):
        dumped_options = raw_options.model_dump()
        options: dict[str, Any] = dumped_options if isinstance(dumped_options, dict) else {}
    elif hasattr(raw_options, "dict"):
        dumped_options = raw_options.dict()
        options = dumped_options if isinstance(dumped_options, dict) else {}
    elif isinstance(raw_options, dict):
        options = raw_options
    else:
        options = {}
    max_cost = options.get("max_cost_usd")
    budget_ceiling = options.get("budget_ceiling")
    estimated = float(batch.estimated_cost_usd or 0.0)
    if isinstance(max_cost, (int, float)) and estimated > float(max_cost):
        raise ApiError(422, "BATCH_BUDGET_EXCEEDED", "Estimated cost exceeds the batch budget.")
    if isinstance(budget_ceiling, (int, float)) and estimated > float(budget_ceiling):
        raise ApiError(
            422,
            "BATCH_BUDGET_CEILING_EXCEEDED",
            "Estimated cost exceeds batch budget ceiling.",
        )

    # Account-creation guard: re-check the snapshot requirement at start so
    # consent/flag revocations after creation still fail closed.
    if options.get("auto_create_accounts"):
        raw_preflight = (batch.selection or {}).get("preflight")
        stored_preflight: dict[str, Any] = raw_preflight if isinstance(raw_preflight, dict) else {}
        creations_required = stored_preflight.get("account_creations_required") or []
        if creations_required:
            raise ApiError(
                409,
                "ACCOUNT_CREATION_CONSENT_REQUIRED",
                "Account creation is required for some portals but consent/flag is missing.",
                details={"account_creations_required": [str(d) for d in creations_required]},
            )

    batch.status = BatchStatus.running
    if batch.started_at is None:
        batch.started_at = _now()
    _recount(batch)
    await db.commit()
    await _publish(
        str(user.id),
        "batch.started",
        {"batch_id": batch_id, "total": int(batch.total or 0), "estimated_cost_usd": estimated},
    )
    # Handle scheduled batches
    scheduled = False
    if batch.options:
        # Normalize options to dict if it's a Pydantic model
        opts_any: Any = batch.options
        opts: dict[str, Any] = {}
        if hasattr(opts_any, "model_dump"):
            dumped = opts_any.model_dump()
            opts = dumped if isinstance(dumped, dict) else {}
        elif isinstance(opts_any, dict):
            opts = opts_any
        scheduled = bool(opts.get("scheduled", False))
        if opts.get("consent_required", False):
            consent_ok = await has_consent(db, str(user.id), "auto_apply", None)
            if not consent_ok:
                raise ApiError(
                    409,
                    "CONSENT_REQUIRED",
                    "Auto-apply consent required for scheduled batches.",
                )

    if scheduled:
        # Mark as queued for recurring execution
        await _publish(
            str(user.id),
            "batch.scheduled",
            {"batch_id": batch_id, "status": "queued_for_recurrence"},
        )
    else:
        await _generate_all(db, user, batch_id)

    # Auto-pause on repeated failures (if enabled)
    if scheduled:
        # Count failed items
        failed_items = [item for item in batch.items if item.stage == ApplyStage.failed]
        if len(failed_items) >= batch.total * 0.6:  # 60% failure threshold
            batch.status = BatchStatus.paused
            await db.commit()
            await _publish(
                str(user.id),
                "batch.paused",
                {"batch_id": batch_id, "reason": "auto-pause: high failure rate"},
            )

    return _detail_out(await _owned_batch(db, user, batch_id))


async def pause_batch(db: AsyncSession, user: User, batch_id: str) -> BatchDetailOut:
    batch = await _owned_batch(db, user, batch_id)
    if _status_value(batch.status) not in ("draft", "queued"):
        raise ApiError(
            409, "INVALID_STATE", "Only a queued batch can be paused; execution is inline."
        )
    batch.status = BatchStatus.paused
    await db.commit()
    return _detail_out(await _owned_batch(db, user, batch_id))


async def cancel_batch(db: AsyncSession, user: User, batch_id: str) -> BatchDetailOut:
    batch = await _owned_batch(db, user, batch_id)
    if _status_value(batch.status) in ("completed", "cancelled"):
        raise ApiError(409, "INVALID_STATE", "A finished batch cannot be cancelled.")
    for item in batch.items:
        if item.stage in (ApplyStage.queued, ApplyStage.generating_resume):
            item.stage = ApplyStage.cancelled
            item.message = "Batch cancelled"
            item.finished_at = _now()
    batch.status = BatchStatus.cancelled
    batch.finished_at = _now()
    _recount(batch)
    await db.commit()
    await _publish(str(user.id), "batch.progress", {"batch_id": batch_id, "counts": _counts(batch)})
    return _detail_out(await _owned_batch(db, user, batch_id))


async def _reusable_generation(db: AsyncSession, user: User, item: BatchItem) -> str | None:
    """A succeeded generation for this item can be reused on a rerun.

    Avoids regenerating (and re-metering) work that already succeeded, which
    is what makes retries incremental rather than a full batch replay.
    """
    if not item.generation_id:
        return None
    generation = await db.get(Generation, str(item.generation_id))
    if (
        generation is None
        or generation.status != GenStatus.succeeded
        or str(generation.user_id) != str(user.id)
        or str(generation.job_id) != str(item.job_id)
    ):
        return None
    return str(generation.id)


async def _finish_running_batch(db: AsyncSession, user: User, batch_id: str) -> BatchDetailOut:
    batch = await _owned_batch(db, user, batch_id)
    if _status_value(batch.status) == "running":
        batch.status = BatchStatus.completed
        batch.finished_at = _now()
        _recount(batch)
        await db.commit()
        batch = await _owned_batch(db, user, batch_id)
    return _detail_out(batch)


async def _queue_retry(db: AsyncSession, user: User, batch_id: str, item_id: str) -> None:
    batch = await _owned_batch(db, user, batch_id)
    item = next((i for i in batch.items if str(i.id) == item_id), None)
    if item is None:
        raise ApiError(404, "NOT_FOUND", "Batch item not found.")
    if _status_value(batch.status) == "cancelled":
        raise ApiError(409, "INVALID_STATE", "A cancelled batch cannot be retried.")
    if item.stage != ApplyStage.failed:
        raise ApiError(409, "INVALID_STATE", "Only failed items can be retried.")

    reusable = await _reusable_generation(db, user, item)
    item.stage = ApplyStage.queued
    item.error = None
    item.finished_at = None
    if reusable:
        # Keep the successful generation and skip regeneration entirely.
        item.generation_id = reusable
        item.stage = ApplyStage.generated
        item.message = "Reused previously generated resume"
        item.attempts = int(item.attempts or 0)
    else:
        item.generation_id = None
    if _status_value(batch.status) in ("completed", "failed"):
        batch.status = BatchStatus.running
        batch.finished_at = None
    _recount(batch)
    await db.commit()
    if not reusable:
        await _run_item(db, user, batch_id, item_id)


async def retry_item(db: AsyncSession, user: User, batch_id: str, item_id: str) -> BatchDetailOut:
    """Retry one failed item; reuse its generation when it already succeeded."""
    await _queue_retry(db, user, batch_id, item_id)
    return await _finish_running_batch(db, user, batch_id)


async def retry_failed_items(db: AsyncSession, user: User, batch_id: str) -> BatchDetailOut:
    """Incrementally heal a batch: rerun only failed items, leave the rest.

    Succeeded/generated/cancelled items are never touched, so a partial
    failure can be repaired without replaying the whole batch. Cancellation
    is checked before each item, matching the start/resume loop.
    """
    batch = await _owned_batch(db, user, batch_id)
    if _status_value(batch.status) == "cancelled":
        raise ApiError(409, "INVALID_STATE", "A cancelled batch cannot be retried.")
    failed_ids = [str(i.id) for i in batch.items if i.stage == ApplyStage.failed]
    if not failed_ids:
        return _detail_out(batch)

    batch.status = BatchStatus.running
    batch.finished_at = None
    await db.commit()
    for item_id in failed_ids:
        current = await _owned_batch(db, user, batch_id)
        if _status_value(current.status) == "cancelled":
            break
        item = next((i for i in current.items if str(i.id) == item_id), None)
        if item is not None and item.stage == ApplyStage.failed:
            await _queue_retry(db, user, batch_id, item_id)
    return await _finish_running_batch(db, user, batch_id)


async def get_batch(db: AsyncSession, user: User, batch_id: str) -> BatchDetailOut:
    return _detail_out(await _owned_batch(db, user, batch_id))


async def list_batches(db: AsyncSession, user: User, *, limit: int = 20) -> list[BatchOut]:
    rows = await db.scalars(
        select(Batch).where(Batch.user_id == user.id).order_by(Batch.created_at.desc()).limit(limit)
    )
    return [_batch_out(batch) for batch in rows.all()]


__all__ = [
    "cancel_batch",
    "create_batch",
    "get_batch",
    "list_batches",
    "pause_batch",
    "retry_failed_items",
    "retry_item",
    "start_batch",
]
