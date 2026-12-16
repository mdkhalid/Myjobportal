"""Admin audit + consent console and break-glass access (F-ADM-07).

- Consent records are admin-visible by user/portal/scope (operational
  metadata, ``require_admin`` only).
- Agent runs/steps and batch outcomes are inspectable without secrets:
  step records carry hashes only (never payloads), runs carry counts/cost.
- Reading a user's *memory content* requires an explicit break-glass
  grant: a reason-bound, time-limited ``break_glass_grants`` row for one
  (admin, user) pair. Grant creation, every memory access, and revocation
  append to ``audit_logs``; expired/revoked/mismatched grants are denied.
- Existing admin writes (adapter status, quota overrides, task replay)
  record audit rows in their own transactions via ``record_audit``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import (
    AgentRun,
    AuditLog,
    Batch,
    BatchStatus,
    BreakGlassGrant,
    Consent,
    ConsentScope,
    Job,
    JobSource,
    JobStatus,
    PreferenceSignal,
    User,
)
from app.modules.admin.audit import record_audit
from app.modules.admin.schemas import (
    AdminAgentRunDetailOut,
    AdminAgentRunOut,
    AdminAgentStepOut,
    AdminBatchDetailOut,
    AdminBatchItemOut,
    AdminBatchOut,
    AdminConsentOut,
    AdminFeedbackAggregateOut,
    AdminFeedbackSummaryOut,
    AdminFeedbackTopCompanyOut,
    AdminSourceOut,
    AuditLogOut,
    BreakGlassGrantOut,
    BreakGlassMemoryOut,
)
from app.modules.memory.service import export_memory
from app.modules.portals.service import require_admin

MIN_REASON_LENGTH = 10


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _enum_str(value: object) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _clamp_limit(limit: int) -> int:
    return min(max(limit, 1), 200)


# ---------------------------------------------------------------------------
# Audit log reads
# ---------------------------------------------------------------------------


def _audit_out(row: AuditLog) -> AuditLogOut:
    return AuditLogOut(
        id=int(row.id),
        actor_id=str(row.actor_id) if row.actor_id else None,
        action=row.action,
        entity=row.entity,
        entity_id=row.entity_id,
        metadata=dict(row.audit_metadata or {}),
        ip=row.ip,
        created_at=_iso(row.created_at),
    )


async def list_audit_logs(
    db: AsyncSession,
    admin: User,
    *,
    actor_id: str | None = None,
    action: str | None = None,
    entity: str | None = None,
    entity_id: str | None = None,
    limit: int = 50,
) -> list[AuditLogOut]:
    require_admin(admin)
    stmt = select(AuditLog)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    rows = (
        await db.scalars(
            stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(
                _clamp_limit(limit)
            )
        )
    ).all()
    return [_audit_out(row) for row in rows]


# ---------------------------------------------------------------------------
# Consent console
# ---------------------------------------------------------------------------


async def list_admin_consents(
    db: AsyncSession,
    admin: User,
    *,
    user_id: str | None = None,
    scope: str | None = None,
    adapter_id: str | None = None,
    granted: bool | None = None,
    limit: int = 100,
) -> list[AdminConsentOut]:
    """All consent records (history, not latest-per-scope), newest first."""
    require_admin(admin)
    stmt = select(Consent, User.email).join(User, Consent.user_id == User.id)
    if user_id:
        stmt = stmt.where(Consent.user_id == user_id)
    if scope:
        try:
            parsed_scope = ConsentScope(scope)
        except ValueError as exc:
            raise ApiError(422, "VALIDATION_ERROR", f"Invalid consent scope: {scope}") from exc
        stmt = stmt.where(Consent.scope == parsed_scope)
    if adapter_id:
        stmt = stmt.where(Consent.adapter_id == adapter_id)
    if granted is not None:
        stmt = stmt.where(Consent.granted.is_(granted))
    rows = (
        await db.execute(
            stmt.order_by(Consent.created_at.desc(), Consent.id.desc()).limit(
                _clamp_limit(limit)
            )
        )
    ).all()
    return [
        AdminConsentOut(
            id=str(consent.id),
            user_id=str(consent.user_id),
            user_email=email,
            scope=_enum_str(consent.scope),
            adapter_id=str(consent.adapter_id) if consent.adapter_id else None,
            granted=bool(consent.granted),
            version=consent.version,
            created_at=_iso(consent.created_at),
        )
        for consent, email in rows
    ]


# ---------------------------------------------------------------------------
# Agent run inspection (hashes/counts only — no payloads or secrets)
# ---------------------------------------------------------------------------


def _agent_run_out(run: AgentRun, email: str | None) -> AdminAgentRunOut:
    return AdminAgentRunOut(
        id=str(run.id),
        user_id=str(run.user_id) if run.user_id else None,
        user_email=email,
        kind=run.kind,
        status=run.status,
        model=run.model,
        steps=int(run.steps or 0),
        tokens_in=run.tokens_in,
        tokens_out=run.tokens_out,
        cost_usd=run.cost_usd,
        error=run.error,
        created_at=_iso(run.created_at),
        finished_at=_iso(run.finished_at),
    )


async def list_admin_agent_runs(
    db: AsyncSession,
    admin: User,
    *,
    user_id: str | None = None,
    status: str | None = None,
    kind: str | None = None,
    limit: int = 50,
) -> list[AdminAgentRunOut]:
    require_admin(admin)
    stmt = select(AgentRun, User.email).outerjoin(User, AgentRun.user_id == User.id)
    if user_id:
        stmt = stmt.where(AgentRun.user_id == user_id)
    if status:
        stmt = stmt.where(AgentRun.status == status)
    if kind:
        stmt = stmt.where(AgentRun.kind == kind)
    rows = (
        await db.execute(
            stmt.order_by(AgentRun.created_at.desc()).limit(_clamp_limit(limit))
        )
    ).all()
    return [_agent_run_out(run, email) for run, email in rows]


async def get_admin_agent_run(
    db: AsyncSession, admin: User, run_id: str
) -> AdminAgentRunDetailOut:
    require_admin(admin)
    row = (
        await db.execute(
            select(AgentRun, User.email)
            .outerjoin(User, AgentRun.user_id == User.id)
            .where(AgentRun.id == run_id)
            .options(selectinload(AgentRun.step_records))
        )
    ).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Agent run not found.")
    run, email = row
    detail = AdminAgentRunDetailOut(**_agent_run_out(run, email).model_dump())
    detail.step_records = [
        AdminAgentStepOut(
            idx=int(step.idx),
            tool=step.tool,
            input_hash=step.input_hash,
            output_hash=step.output_hash,
            evidence_ok=step.evidence_ok,
            latency_ms=step.latency_ms,
        )
        for step in sorted(run.step_records, key=lambda s: s.idx)
    ]
    return detail


# ---------------------------------------------------------------------------
# Batch monitor (stages/counts only — no resume content)
# ---------------------------------------------------------------------------


def _batch_out(batch: Batch, email: str | None) -> AdminBatchOut:
    return AdminBatchOut(
        id=str(batch.id),
        user_id=str(batch.user_id),
        user_email=email,
        status=_enum_str(batch.status),
        total=int(batch.total or 0),
        queued=int(batch.queued or 0),
        running=int(batch.running or 0),
        succeeded=int(batch.succeeded or 0),
        failed=int(batch.failed or 0),
        skipped=int(batch.skipped or 0),
        awaiting_user=int(batch.awaiting_user or 0),
        estimated_cost_usd=batch.estimated_cost_usd,
        created_at=_iso(batch.created_at),
        started_at=_iso(batch.started_at),
        finished_at=_iso(batch.finished_at),
    )


async def list_admin_batches(
    db: AsyncSession,
    admin: User,
    *,
    user_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> list[AdminBatchOut]:
    require_admin(admin)
    stmt = select(Batch, User.email).join(User, Batch.user_id == User.id)
    if user_id:
        stmt = stmt.where(Batch.user_id == user_id)
    if status:
        try:
            parsed_status = BatchStatus(status)
        except ValueError as exc:
            raise ApiError(422, "VALIDATION_ERROR", f"Invalid batch status: {status}") from exc
        stmt = stmt.where(Batch.status == parsed_status)
    rows = (
        await db.execute(
            stmt.order_by(Batch.created_at.desc()).limit(_clamp_limit(limit))
        )
    ).all()
    return [_batch_out(batch, email) for batch, email in rows]


async def get_admin_batch(db: AsyncSession, admin: User, batch_id: str) -> AdminBatchDetailOut:
    require_admin(admin)
    row = (
        await db.execute(
            select(Batch, User.email)
            .join(User, Batch.user_id == User.id)
            .where(Batch.id == batch_id)
            .options(selectinload(Batch.items))
        )
    ).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Batch not found.")
    batch, email = row
    detail = AdminBatchDetailOut(**_batch_out(batch, email).model_dump())
    detail.items = [
        AdminBatchItemOut(
            id=str(item.id),
            job_id=str(item.job_id),
            stage=_enum_str(item.stage),
            message=item.message,
            attempts=int(item.attempts or 0),
            error=item.error,
            generation_id=str(item.generation_id) if item.generation_id else None,
            application_id=str(item.application_id) if item.application_id else None,
            position=int(item.position or 0),
            finished_at=_iso(item.finished_at),
        )
        for item in sorted(batch.items, key=lambda i: int(i.position or 0))
    ]
    return detail


# ---------------------------------------------------------------------------
# Break-glass grants + gated memory read
# ---------------------------------------------------------------------------


def _grant_active(grant: BreakGlassGrant) -> bool:
    return grant.revoked_at is None and grant.expires_at > _now()


def _grant_out(grant: BreakGlassGrant, email: str | None = None) -> BreakGlassGrantOut:
    return BreakGlassGrantOut(
        id=str(grant.id),
        admin_id=str(grant.admin_id),
        user_id=str(grant.user_id),
        user_email=email,
        reason=grant.reason,
        created_at=_iso(grant.created_at),
        expires_at=_iso(grant.expires_at),
        revoked_at=_iso(grant.revoked_at),
        active=_grant_active(grant),
    )


async def create_break_glass(
    db: AsyncSession,
    admin: User,
    *,
    user_id: str,
    reason: str,
    ttl_minutes: int | None = None,
    ip: str | None = None,
) -> BreakGlassGrantOut:
    require_admin(admin)
    target = await db.get(User, str(user_id))
    if target is None:
        raise ApiError(404, "NOT_FOUND", "User not found.")
    clean_reason = reason.strip()
    if len(clean_reason) < MIN_REASON_LENGTH:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Break-glass requires a reason of at least {MIN_REASON_LENGTH} characters.",
        )
    settings = get_settings()
    requested = ttl_minutes or settings.break_glass_ttl_minutes
    ttl = min(max(int(requested), 1), settings.break_glass_max_ttl_minutes)
    grant = BreakGlassGrant(
        id=str(uuid4()),
        admin_id=str(admin.id),
        user_id=str(target.id),
        reason=clean_reason,
        expires_at=_now() + timedelta(minutes=ttl),
    )
    db.add(grant)
    await db.flush()
    await record_audit(
        db,
        actor_id=str(admin.id),
        action="break_glass.granted",
        entity="user",
        entity_id=str(target.id),
        metadata={
            "grant_id": str(grant.id),
            "reason": clean_reason,
            "expires_at": _iso(grant.expires_at),
            "ttl_minutes": ttl,
        },
        ip=ip,
    )
    await db.commit()
    await db.refresh(grant)
    return _grant_out(grant, target.email)


async def list_break_glass(
    db: AsyncSession,
    admin: User,
    *,
    user_id: str | None = None,
    admin_id: str | None = None,
    active_only: bool = False,
    limit: int = 50,
) -> list[BreakGlassGrantOut]:
    require_admin(admin)
    stmt = select(BreakGlassGrant, User.email).join(User, BreakGlassGrant.user_id == User.id)
    if user_id:
        stmt = stmt.where(BreakGlassGrant.user_id == user_id)
    if admin_id:
        stmt = stmt.where(BreakGlassGrant.admin_id == admin_id)
    if active_only:
        stmt = stmt.where(
            BreakGlassGrant.revoked_at.is_(None), BreakGlassGrant.expires_at > _now()
        )
    rows = (
        await db.execute(
            stmt.order_by(BreakGlassGrant.created_at.desc()).limit(_clamp_limit(limit))
        )
    ).all()
    return [_grant_out(grant, email) for grant, email in rows]


async def _owned_grant(db: AsyncSession, admin: User, grant_id: str) -> BreakGlassGrant:
    grant = await db.scalar(
        select(BreakGlassGrant).where(
            BreakGlassGrant.id == grant_id, BreakGlassGrant.admin_id == admin.id
        )
    )
    if grant is None:
        raise ApiError(404, "NOT_FOUND", "Break-glass grant not found.")
    return grant


async def revoke_break_glass(
    db: AsyncSession, admin: User, grant_id: str, *, ip: str | None = None
) -> BreakGlassGrantOut:
    require_admin(admin)
    grant = await _owned_grant(db, admin, grant_id)
    target = await db.get(User, str(grant.user_id))
    if grant.revoked_at is None:
        grant.revoked_at = _now()
        await record_audit(
            db,
            actor_id=str(admin.id),
            action="break_glass.revoked",
            entity="user",
            entity_id=str(grant.user_id),
            metadata={"grant_id": str(grant.id)},
            ip=ip,
        )
        await db.commit()
        await db.refresh(grant)
    return _grant_out(grant, target.email if target is not None else None)


async def get_break_glass_memory(
    db: AsyncSession,
    admin: User,
    *,
    user_id: str,
    grant_id: str | None,
    ip: str | None = None,
) -> BreakGlassMemoryOut:
    """Read one user's memory under a valid grant; every access is audited."""
    require_admin(admin)
    if not grant_id:
        raise ApiError(
            403,
            "BREAK_GLASS_REQUIRED",
            "A break-glass grant is required to read user memory content.",
        )
    grant = await db.scalar(
        select(BreakGlassGrant).where(
            BreakGlassGrant.id == grant_id,
            BreakGlassGrant.admin_id == admin.id,
            BreakGlassGrant.user_id == user_id,
        )
    )
    if grant is None:
        raise ApiError(
            403,
            "BREAK_GLASS_REQUIRED",
            "A break-glass grant for this admin and user is required.",
        )
    if grant.revoked_at is not None:
        raise ApiError(403, "BREAK_GLASS_REVOKED", "This break-glass grant has been revoked.")
    if grant.expires_at <= _now():
        raise ApiError(403, "BREAK_GLASS_EXPIRED", "This break-glass grant has expired.")

    target = await db.get(User, str(user_id))
    if target is None:
        raise ApiError(404, "NOT_FOUND", "User not found.")
    data = await export_memory(db, target)
    await record_audit(
        db,
        actor_id=str(admin.id),
        action="break_glass.accessed",
        entity="user",
        entity_id=str(target.id),
        metadata={
            "grant_id": str(grant.id),
            "reason": grant.reason,
            "counts": {
                "facts": len(data.get("facts") or []),
                "answers": len(data.get("answers") or []),
                "events": len(data.get("events") or []),
            },
        },
        ip=ip,
        commit=True,
    )
    return BreakGlassMemoryOut(
        exported_at=str(data.get("exported_at") or _iso(_now())),
        facts=list(data.get("facts") or []),
        answers=list(data.get("answers") or []),
        preferences=dict(data.get("preferences") or {}),
        events=list(data.get("events") or []),
    )


# ---------------------------------------------------------------------------
# Source health & admin controls (F-JOB-07 / F-ADM-01)
# ---------------------------------------------------------------------------


def _source_out(
    source: JobSource, *, job_count: int = 0, active_job_count: int = 0
) -> AdminSourceOut:
    return AdminSourceOut(
        id=str(source.id),
        name=source.name,
        type=source.type,
        enabled=bool(source.enabled),
        last_synced_at=_iso(source.last_synced_at),
        last_error=source.last_error,
        job_count=job_count,
        active_job_count=active_job_count,
        created_at=_iso(source.created_at),
    )


async def list_sources(db: AsyncSession, admin: User) -> list[AdminSourceOut]:
    require_admin(admin)
    rows = list((await db.scalars(select(JobSource).order_by(JobSource.created_at.asc()))).all())
    if not rows:
        return []
    counts = dict(
        (
            await db.execute(
                select(Job.source_id, func.count(Job.id)).group_by(Job.source_id)
            )
        ).all()
    )
    active_counts = dict(
        (
            await db.execute(
                select(Job.source_id, func.count(Job.id))
                .where(Job.status == JobStatus.active)
                .group_by(Job.source_id)
            )
        ).all()
    )
    return [
        _source_out(
            s,
            job_count=int(counts.get(s.id, 0) or 0),
            active_job_count=int(active_counts.get(s.id, 0) or 0),
        )
        for s in rows
    ]


async def patch_source(
    db: AsyncSession,
    admin: User,
    source_id: str,
    *,
    enabled: bool | None = None,
    config: dict[str, Any] | None = None,
    ip: str | None = None,
) -> AdminSourceOut:
    require_admin(admin)
    source = await db.get(JobSource, source_id)
    if source is None:
        raise ApiError(404, "NOT_FOUND", "Source not found.")
    if enabled is not None:
        source.enabled = bool(enabled)
    if config is not None:
        source.config = dict(config)
    await db.commit()
    await db.refresh(source)
    await record_audit(
        db,
        actor_id=str(admin.id),
        action="source.updated",
        entity="job_source",
        entity_id=str(source.id),
        metadata={"enabled": source.enabled},
        ip=ip,
        commit=True,
    )
    return _source_out(source)


async def trigger_source_sync(
    db: AsyncSession, admin: User, source_id: str, *, ip: str | None = None
) -> dict[str, Any]:
    require_admin(admin)
    source = await db.get(JobSource, source_id)
    if source is None:
        raise ApiError(404, "NOT_FOUND", "Source not found.")
    if not source.enabled:
        raise ApiError(409, "SOURCE_DISABLED", "Enable the source before syncing it.")
    from app.modules.ingestion.service import ingest_source

    try:
        result = await ingest_source(db, source.name)
    except Exception as exc:
        source.last_error = str(exc)[:500]
        source.last_synced_at = _now()
        await db.commit()
        await record_audit(
            db,
            actor_id=str(admin.id),
            action="source.sync_failed",
            entity="job_source",
            entity_id=str(source.id),
            metadata={"error": source.last_error},
            ip=ip,
            commit=True,
        )
        raise ApiError(502, "SOURCE_SYNC_FAILED", f"Source sync failed: {exc}") from exc

    await record_audit(
        db,
        actor_id=str(admin.id),
        action="source.synced",
        entity="job_source",
        entity_id=str(source.id),
        metadata=dict(result),
        ip=ip,
        commit=True,
    )
    return {"source": source.name, **result}


# ---------------------------------------------------------------------------
# Match feedback aggregates (F-MATCH-05 admin view)
# ---------------------------------------------------------------------------


async def get_feedback_summary(
    db: AsyncSession, admin: User, *, limit: int = 10
) -> AdminFeedbackSummaryOut:
    require_admin(admin)
    limit = min(max(limit, 1), 50)

    total_rows = (
        await db.execute(
            select(PreferenceSignal.action, func.count(PreferenceSignal.id))
            .group_by(PreferenceSignal.action)
            .order_by(func.count(PreferenceSignal.id).desc())
        )
    ).all()
    totals = [
        AdminFeedbackAggregateOut(action=str(action), count=int(count))
        for action, count in total_rows
    ]

    # Aggregate top companies in Python over a bounded recent window.
    recent = list(
        (
            await db.scalars(
                select(PreferenceSignal).order_by(PreferenceSignal.created_at.desc()).limit(2000)
            )
        ).all()
    )
    saved_counts: dict[str, int] = {}
    dismissed_counts: dict[str, int] = {}
    for sig in recent:
        features = sig.features if isinstance(sig.features, dict) else {}
        company = features.get("company")
        if not isinstance(company, str) or not company:
            continue
        key = company.strip()
        if sig.action == "saved":
            saved_counts[key] = saved_counts.get(key, 0) + 1
        elif sig.action == "dismissed":
            dismissed_counts[key] = dismissed_counts.get(key, 0) + 1

    top_saved = [
        AdminFeedbackTopCompanyOut(company=k, count=v)
        for k, v in sorted(saved_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:limit]
    ]
    top_dismissed = [
        AdminFeedbackTopCompanyOut(company=k, count=v)
        for k, v in sorted(dismissed_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:limit]
    ]

    recent_out: list[dict[str, Any]] = []
    for sig in recent[:limit]:
        recent_out.append(
            {
                "id": str(sig.id),
                "user_id": str(sig.user_id),
                "job_id": str(sig.job_id) if sig.job_id else None,
                "action": sig.action,
                "weight": sig.weight,
                "company": (
                    (sig.features or {}).get("company")
                    if isinstance(sig.features, dict)
                    else None
                ),
                "created_at": _iso(sig.created_at),
            }
        )

    return AdminFeedbackSummaryOut(
        totals=totals,
        top_saved_companies=top_saved,
        top_dismissed_companies=top_dismissed,
        recent_signals=recent_out,
    )
