"""Usage metering, quotas, and cost/usage dashboards (F-ADM-03, F-GEN-08, F-BATCH-05).

Cost/token data already lives on ``generations`` and ``agent_runs``; this
module aggregates it for the current user and for admins, resolves effective
quota limits (global settings overlaid by per-user admin overrides), and
provides the enforcement guards used by the generation/application/batch
write paths.

No unified LLM ledger exists yet: deterministic local execution reports
$0 and null tokens, and browser/apply spend is unmetered (dry-run/parked
handoffs). The read model and caps are therefore real for counts and will
light up with cost once a paid provider reports usage.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import (
    AgentRun,
    Application,
    Batch,
    Generation,
    GenStatus,
    User,
    UserQuotaOverride,
)
from app.modules.admin.audit import record_audit
from app.modules.portals.service import require_admin
from app.modules.usage.schemas import (
    AdminUsageOut,
    QuotaMetric,
    QuotaOverrideOut,
    TopUserUsage,
    UsageMeOut,
    UsageModelBreakdown,
    UsagePoint,
    UsagePurposeBreakdown,
    UsageTotals,
)

ALLOWED_OVERRIDE_KEYS = {
    "monthly_generation_limit",
    "monthly_application_limit",
    "daily_batch_limit",
}

USER_NOTES = [
    "Deterministic local generation and the matching agent report $0 cost and no token "
    "usage; metering activates when an LLM provider is wired.",
    "Browser/apply spend is not metered yet: dry runs and parked handoffs do not submit "
    "applications or incur cost.",
]

ADMIN_NOTE = (
    "Admin-wide reads and cross-user override writes are authorized at the application "
    "layer (require_admin). RLS is enabled-not-FORCEd on the owner connection; under the "
    "future non-owner app role these cross-user admin paths need a privileged/SECURITY "
    "DEFINER route (see migration phase2_010)."
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _pos_or_none(value: int | None) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value > 0 else None


def _month_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        nxt = start.replace(year=start.year + 1, month=1)
    else:
        nxt = start.replace(month=start.month + 1)
    return start, nxt


def _day_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


async def resolve_limits(db: AsyncSession, user_id: str) -> dict[str, int | None]:
    """Effective limits: global defaults overlaid by an admin override row."""
    settings = get_settings()
    limits: dict[str, int | None] = {
        "monthly_generation_limit": _pos_or_none(settings.monthly_generation_limit),
        "monthly_application_limit": _pos_or_none(settings.monthly_application_limit),
        "daily_batch_limit": _pos_or_none(settings.daily_batch_limit),
    }
    row = await db.get(UserQuotaOverride, str(user_id))
    if row is not None and isinstance(row.overrides, dict):
        for key, val in row.overrides.items():
            if key not in ALLOWED_OVERRIDE_KEYS:
                continue
            if val is None:
                limits[key] = None
            elif isinstance(val, bool) or not isinstance(val, int):
                continue
            elif val >= 1:
                limits[key] = val
    return limits


def _metric(
    limit: int | None,
    used: int,
    *,
    period: str,
    reset_at: datetime | None,
    threshold: float,
) -> QuotaMetric:
    remaining = None if limit is None else max(0, limit - used)
    percent = None if not limit else round(100.0 * used / limit, 1)
    warning = bool(limit and limit > 0 and used < limit and used / limit >= threshold)
    exceeded = bool(limit is not None and used >= limit)
    return QuotaMetric(
        limit=limit,
        used=used,
        remaining=remaining,
        percent=percent,
        warning=warning,
        exceeded=exceeded,
        period=period,
        reset_at=_iso(reset_at),
    )


def _quota_metrics(
    *,
    limits: dict[str, int | None],
    generations_used: int,
    applications_used: int,
    batches_today: int,
    month_reset: datetime,
    day_reset: datetime,
    threshold: float,
) -> dict[str, QuotaMetric]:
    return {
        "monthly_generation_limit": _metric(
            limits["monthly_generation_limit"],
            generations_used,
            period="monthly",
            reset_at=month_reset,
            threshold=threshold,
        ),
        "monthly_application_limit": _metric(
            limits["monthly_application_limit"],
            applications_used,
            period="monthly",
            reset_at=month_reset,
            threshold=threshold,
        ),
        "daily_batch_limit": _metric(
            limits["daily_batch_limit"],
            batches_today,
            period="daily",
            reset_at=day_reset,
            threshold=threshold,
        ),
    }


async def get_user_quotas(db: AsyncSession, user: User) -> dict[str, QuotaMetric]:
    """Current quota metrics (same shape as ``GET /usage/me`` quotas)."""
    uid = str(user.id)
    now = _now()
    month_start, month_reset = _month_bounds(now)
    day_start, day_reset = _day_bounds(now)
    limits = await resolve_limits(db, uid)
    generations_used = await db.scalar(
        select(func.count(Generation.id)).where(
            Generation.user_id == uid, Generation.created_at >= month_start
        )
    )
    applications_used = await db.scalar(
        select(func.count(Application.id)).where(
            Application.user_id == uid, Application.created_at >= month_start
        )
    )
    batches_today = await db.scalar(
        select(func.count(Batch.id)).where(
            Batch.user_id == uid, Batch.created_at >= day_start
        )
    )
    return _quota_metrics(
        limits=limits,
        generations_used=int(generations_used or 0),
        applications_used=int(applications_used or 0),
        batches_today=int(batches_today or 0),
        month_reset=month_reset,
        day_reset=day_reset,
        threshold=get_settings().quota_warning_threshold,
    )


async def _period_totals(db: AsyncSession, user_id: str | None, start: datetime) -> UsageTotals:
    gen_stmt = select(
        func.count(Generation.id),
        func.coalesce(func.sum(Generation.tokens_in), 0),
        func.coalesce(func.sum(Generation.tokens_out), 0),
        func.coalesce(func.sum(Generation.cost_usd), 0.0),
    ).where(Generation.created_at >= start)
    ok_stmt = select(func.count(Generation.id)).where(
        Generation.created_at >= start, Generation.status == GenStatus.succeeded
    )
    agent_stmt = select(
        func.count(AgentRun.id),
        func.coalesce(func.sum(AgentRun.tokens_in), 0),
        func.coalesce(func.sum(AgentRun.tokens_out), 0),
        func.coalesce(func.sum(AgentRun.cost_usd), 0.0),
    ).where(AgentRun.created_at >= start)
    app_stmt = select(func.count(Application.id)).where(Application.created_at >= start)
    batch_stmt = select(func.count(Batch.id)).where(Batch.created_at >= start)

    if user_id is not None:
        gen_stmt = gen_stmt.where(Generation.user_id == user_id)
        ok_stmt = ok_stmt.where(Generation.user_id == user_id)
        agent_stmt = agent_stmt.where(AgentRun.user_id == user_id)
        app_stmt = app_stmt.where(Application.user_id == user_id)
        batch_stmt = batch_stmt.where(Batch.user_id == user_id)

    grow = (await db.execute(gen_stmt)).one()
    gen_ok = await db.scalar(ok_stmt)
    arow = (await db.execute(agent_stmt)).one()
    app_count = await db.scalar(app_stmt)
    batch_count = await db.scalar(batch_stmt)

    return UsageTotals(
        generations=int(grow[0] or 0),
        generations_succeeded=int(gen_ok or 0),
        agent_runs=int(arow[0] or 0),
        applications=int(app_count or 0),
        batches=int(batch_count or 0),
        tokens_in=int(grow[1] or 0) + int(arow[1] or 0),
        tokens_out=int(grow[2] or 0) + int(arow[2] or 0),
        cost_usd=round(float(grow[3] or 0.0) + float(arow[3] or 0.0), 4),
    )


def _buckets(now: datetime, days: int = 14) -> tuple[datetime, list[UsagePoint], dict[str, int]]:
    start = (now - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    points: list[UsagePoint] = []
    index: dict[str, int] = {}
    for i in range(days):
        key = (start + timedelta(days=i)).date().isoformat()
        index[key] = len(points)
        points.append(UsagePoint(date=key))
    return start, points, index


async def _daily_map(
    db: AsyncSession,
    model: type[Any],
    cost_column: Any | None,
    user_id: str | None,
    start: datetime,
) -> dict[str, tuple[int, float]]:
    day = func.date_trunc("day", model.created_at)
    stmt = select(day, func.count(model.id)).where(model.created_at >= start)
    if user_id is not None:
        stmt = stmt.where(model.user_id == user_id)
    if cost_column is not None:
        stmt = stmt.add_columns(func.coalesce(func.sum(cost_column), 0.0))
    stmt = stmt.group_by(day)

    rows = (await db.execute(stmt)).all()
    out: dict[str, tuple[int, float]] = {}
    for row in rows:
        value = row[0]
        key = value.date().isoformat() if hasattr(value, "date") else str(value)[:10]
        count = int(row[1] or 0)
        cost = float(row[2] or 0.0) if cost_column is not None and len(row) > 2 else 0.0
        out[key] = (count, cost)
    return out


def _fill_daily(
    points: list[UsagePoint],
    index: dict[str, int],
    *,
    gen: dict[str, tuple[int, float]],
    agent: dict[str, tuple[int, float]],
    app: dict[str, tuple[int, float]],
) -> None:
    for key, (count, cost) in gen.items():
        i = index.get(key)
        if i is not None:
            points[i].generations += count
            points[i].cost_usd += cost
    for key, (count, cost) in agent.items():
        i = index.get(key)
        if i is not None:
            points[i].agent_runs += count
            points[i].cost_usd += cost
    for key, (count, _cost) in app.items():
        i = index.get(key)
        if i is not None:
            points[i].applications += count
    for point in points:
        point.cost_usd = round(point.cost_usd, 4)


async def get_user_usage(db: AsyncSession, user: User) -> UsageMeOut:
    uid = str(user.id)
    now = _now()
    month_start, month_reset = _month_bounds(now)
    day_start, day_reset = _day_bounds(now)
    threshold = get_settings().quota_warning_threshold

    totals = await _period_totals(db, uid, month_start)
    limits = await resolve_limits(db, uid)

    batches_today = await db.scalar(
        select(func.count(Batch.id)).where(
            Batch.user_id == uid, Batch.created_at >= day_start
        )
    )

    quotas = _quota_metrics(
        limits=limits,
        generations_used=totals.generations,
        applications_used=totals.applications,
        batches_today=int(batches_today or 0),
        month_reset=month_reset,
        day_reset=day_reset,
        threshold=threshold,
    )

    series_start, points, index = _buckets(now)
    gen_map = await _daily_map(db, Generation, Generation.cost_usd, uid, series_start)
    agent_map = await _daily_map(db, AgentRun, AgentRun.cost_usd, uid, series_start)
    app_map = await _daily_map(db, Application, None, uid, series_start)
    _fill_daily(points, index, gen=gen_map, agent=agent_map, app=app_map)

    return UsageMeOut(
        period={
            "month": now.strftime("%Y-%m"),
            "start": _iso(month_start),
            "reset_at": _iso(month_reset),
        },
        totals=totals,
        quotas=quotas,
        daily=points,
        notes=list(USER_NOTES),
    )


async def _by_model(db: AsyncSession, start: datetime) -> list[UsageModelBreakdown]:
    merged: dict[str, UsageModelBreakdown] = {}

    gen_rows = (
        await db.execute(
            select(
                Generation.model,
                func.count(Generation.id),
                func.coalesce(func.sum(Generation.tokens_in), 0),
                func.coalesce(func.sum(Generation.tokens_out), 0),
                func.coalesce(func.sum(Generation.cost_usd), 0.0),
            )
            .where(Generation.created_at >= start)
            .group_by(Generation.model)
        )
    ).all()
    for model, count, tin, tout, cost in gen_rows:
        label = str(model or "unset")
        item = merged.setdefault(label, UsageModelBreakdown(model=label))
        item.generations += int(count or 0)
        item.tokens_in += int(tin or 0)
        item.tokens_out += int(tout or 0)
        item.cost_usd += float(cost or 0.0)

    agent_rows = (
        await db.execute(
            select(
                AgentRun.model,
                func.count(AgentRun.id),
                func.coalesce(func.sum(AgentRun.tokens_in), 0),
                func.coalesce(func.sum(AgentRun.tokens_out), 0),
                func.coalesce(func.sum(AgentRun.cost_usd), 0.0),
            )
            .where(AgentRun.created_at >= start)
            .group_by(AgentRun.model)
        )
    ).all()
    for model, count, tin, tout, cost in agent_rows:
        label = str(model or "unset")
        item = merged.setdefault(label, UsageModelBreakdown(model=label))
        item.agent_runs += int(count or 0)
        item.tokens_in += int(tin or 0)
        item.tokens_out += int(tout or 0)
        item.cost_usd += float(cost or 0.0)

    for item in merged.values():
        item.cost_usd = round(item.cost_usd, 4)
    return sorted(merged.values(), key=lambda x: (x.cost_usd, x.generations), reverse=True)


async def _by_purpose(db: AsyncSession, start: datetime) -> list[UsagePurposeBreakdown]:
    items: list[UsagePurposeBreakdown] = []

    gen_rows = (
        await db.execute(
            select(
                Generation.type,
                func.count(Generation.id),
                func.coalesce(func.sum(Generation.cost_usd), 0.0),
            )
            .where(Generation.created_at >= start)
            .group_by(Generation.type)
        )
    ).all()
    for gen_type, count, cost in gen_rows:
        kind = gen_type.value if hasattr(gen_type, "value") else str(gen_type)
        items.append(
            UsagePurposeBreakdown(
                purpose="generation",
                kind=kind,
                count=int(count or 0),
                cost_usd=round(float(cost or 0.0), 4),
            )
        )

    agent_rows = (
        await db.execute(
            select(
                AgentRun.kind,
                func.count(AgentRun.id),
                func.coalesce(func.sum(AgentRun.cost_usd), 0.0),
            )
            .where(AgentRun.created_at >= start)
            .group_by(AgentRun.kind)
        )
    ).all()
    for kind, count, cost in agent_rows:
        items.append(
            UsagePurposeBreakdown(
                purpose="agent",
                kind=str(kind or "unset"),
                count=int(count or 0),
                cost_usd=round(float(cost or 0.0), 4),
            )
        )

    return items


async def _top_users(db: AsyncSession, start: datetime) -> list[TopUserUsage]:
    rows = (
        await db.execute(
            select(
                Generation.user_id,
                User.email,
                func.count(Generation.id),
                func.coalesce(func.sum(Generation.cost_usd), 0.0),
            )
            .join(User, User.id == Generation.user_id)
            .where(Generation.created_at >= start)
            .group_by(Generation.user_id, User.email)
            .order_by(func.count(Generation.id).desc())
            .limit(10)
        )
    ).all()
    return [
        TopUserUsage(
            user_id=str(uid),
            email=email,
            generations=int(count or 0),
            cost_usd=round(float(cost or 0.0), 4),
        )
        for uid, email, count, cost in rows
    ]


async def _list_overrides(db: AsyncSession) -> list[QuotaOverrideOut]:
    rows = (
        await db.execute(
            select(UserQuotaOverride, User.email)
            .join(User, User.id == UserQuotaOverride.user_id)
            .order_by(UserQuotaOverride.updated_at.desc())
        )
    ).all()
    return [
        QuotaOverrideOut(
            user_id=str(row.user_id),
            email=email,
            overrides={
                str(k): cast("int | None", v) for k, v in dict(row.overrides or {}).items()
            },
            updated_by=str(row.updated_by) if row.updated_by else None,
            updated_at=_iso(row.updated_at),
        )
        for row, email in rows
    ]


async def get_admin_usage(
    db: AsyncSession, admin: User,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    group_by: str | None = None,
) -> AdminUsageOut:
    require_admin(admin)
    now = _now()
    month_start, month_reset = _month_bounds(now)
    users_total = await db.scalar(select(func.count(User.id)))

    # Determine the date filter window.
    if date_from:
        try:
            from_date = datetime.fromisoformat(date_from)
        except ValueError:
            raise ApiError(422, "VALIDATION_ERROR", "Invalid ISO date format for `date_from`.")
        if date_to:
            try:
                to_date = datetime.fromisoformat(date_to)
            except ValueError:
                raise ApiError(422, "VALIDATION_ERROR", "Invalid ISO date format for `date_to`.")
            if to_date < from_date:
                raise ApiError(422, "VALIDATION_ERROR", "`date_to` must be >= `date_from`.")
            window_start = from_date
            window_end = to_date
        else:
            window_start = from_date
            window_end = None
    else:
        window_start = month_start
        window_end = None

    # ------------------------------------------------------------------
    # Totals under the date window
    # ------------------------------------------------------------------
    totals = await _period_totals(db, None, window_start if window_start else month_start)

    # ------------------------------------------------------------------
    # Daily map under the date window
    # ------------------------------------------------------------------
    if window_end:
        # truncate to `to` inclusive (date_trunc already floors to day start)
        effective_start = window_start if window_start else month_start
        # ensure we don't go past `to`; _buckets already builds 14-day window from now,
        # so we just filter the daily map afterwards.
        pass

    series_start, points, index = _buckets(now)
    gen_map = await _daily_map(db, Generation, Generation.cost_usd, None, series_start)
    agent_map = await _daily_map(db, AgentRun, AgentRun.cost_usd, None, series_start)
    app_map = await _daily_map(db, Application, None, None, series_start)
    _fill_daily(points, index, gen=gen_map, agent=agent_map, app=app_map)

    # Clip daily points to the user-requested window.
    if date_from or date_to:
        filtered: list[UsagePoint] = []
        for p in points:
            p_date = datetime.fromisoformat(p.date)
            if (not date_from or p_date >= datetime.fromisoformat(date_from)) and (
                not date_to or p_date <= datetime.fromisoformat(date_to)
            ):
                filtered.append(p)
        points = filtered

    # ------------------------------------------------------------------
    # Group-by breakdown
    # ------------------------------------------------------------------
    if group_by == "model":
        breakdown = await _by_model(db, window_start if window_start else month_start)
    elif group_by == "purpose":
        breakdown = await _by_purpose(db, window_start if window_start else month_start)
    elif group_by == "user":
        breakdown = await _top_users(db, window_start if window_start else month_start)
    else:
        breakdown: list[Any] = []
        breakdown = []  # no group_by → return empty (callers currently expect lists)

    # ------------------------------------------------------------------
    # Budget: spent within the window (for display; quotas are monthly)
    # ------------------------------------------------------------------
    spent = totals.cost_usd  # monthly total; callers may want window-specific
    budget_total = get_settings().monthly_budget_usd
    budget = {
        "monthly_budget_usd": float(budget_total),
        "spent_usd": spent,
        "remaining_usd": round(max(0.0, budget_total - spent), 4),
        "percent": round(100.0 * spent / budget_total, 1) if budget_total > 0 else None,
    }

    # ------------------------------------------------------------------
    # Period string: reflect the actual window if requested
    # ------------------------------------------------------------------
    if date_from or date_to:
        if date_from and date_to:
            period_start = datetime.fromisoformat(date_from)
            period_end = datetime.fromisoformat(date_to)
        elif date_from:
            period_start = datetime.fromisoformat(date_from)
            period_end = now
        else:
            period_start = month_start
            period_end = datetime.fromisoformat(date_to)
        period_label = f"{period_start.strftime('%Y-%m-%d')} – {period_end.strftime('%Y-%m-%d')}"
    else:
        period_label = now.strftime("%Y-%m")

    return AdminUsageOut(
        period={"month": period_label, "start": _iso(window_start if window_start else month_start), "reset_at": _iso(month_reset)},
        users=int(users_total or 0),
        totals=totals,
        budget=budget,
        by_model=breakdown if group_by == "model" else [],
        by_purpose=breakdown if group_by == "purpose" else [],
        daily=points,
        top_users=breakdown if group_by == "user" else [],
        overrides=await _list_overrides(db),
        notes=[*USER_NOTES, ADMIN_NOTE],
    )


async def upsert_override(
    db: AsyncSession,
    admin: User,
    target_user_id: str,
    overrides: dict[str, int | None],
) -> QuotaOverrideOut:
    require_admin(admin)
    target = await db.get(User, str(target_user_id))
    if target is None:
        raise ApiError(404, "NOT_FOUND", "User not found.")
    if not isinstance(overrides, dict):
        raise ApiError(422, "VALIDATION_ERROR", "overrides must be an object of key/value pairs.")

    clean: dict[str, int | None] = {}
    for key, val in overrides.items():
        if key not in ALLOWED_OVERRIDE_KEYS:
            raise ApiError(422, "VALIDATION_ERROR", f"Unknown quota key: {key}")
        if val is None:
            clean[key] = None
        elif isinstance(val, bool) or not isinstance(val, int) or val < 1:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Invalid value for {key}: {val!r} (expected a positive integer or null).",
            )
        else:
            clean[key] = val

    row = await db.get(UserQuotaOverride, str(target_user_id))
    if not clean:
        if row is not None:
            await db.delete(row)
        await record_audit(
            db,
            actor_id=str(admin.id),
            action="quota_override.cleared",
            entity="user",
            entity_id=str(target.id),
            metadata={"overrides": {}, "existed": row is not None},
        )
        await db.commit()
        return QuotaOverrideOut(
            user_id=str(target.id),
            email=target.email,
            overrides={},
            updated_by=str(admin.id),
            updated_at=None,
        )

    if row is None:
        row = UserQuotaOverride(
            user_id=str(target.id),
            overrides=clean,
            updated_by=str(admin.id),
        )
        db.add(row)
    else:
        row.overrides = cast("dict[str, object]", clean)
        row.updated_by = str(admin.id)
    await record_audit(
        db,
        actor_id=str(admin.id),
        action="quota_override.set",
        entity="user",
        entity_id=str(target.id),
        metadata={"overrides": dict(clean)},
    )
    await db.commit()
    await db.refresh(row)

    return QuotaOverrideOut(
        user_id=str(target.id),
        email=target.email,
        overrides={
            str(k): cast("int | None", v) for k, v in dict(row.overrides or {}).items()
        },
        updated_by=str(row.updated_by) if row.updated_by else None,
        updated_at=_iso(row.updated_at),
    )


async def delete_override(db: AsyncSession, admin: User, target_user_id: str) -> None:
    require_admin(admin)
    row = await db.get(UserQuotaOverride, str(target_user_id))
    existed = row is not None
    if row is not None:
        await db.delete(row)
    await record_audit(
        db,
        actor_id=str(admin.id),
        action="quota_override.cleared",
        entity="user",
        entity_id=str(target_user_id),
        metadata={"existed": existed},
    )
    await db.commit()


async def enforce_generation_quota(db: AsyncSession, user: User) -> None:
    uid = str(user.id)
    now = _now()
    _start, reset = _month_bounds(now)
    limits = await resolve_limits(db, uid)
    limit = limits["monthly_generation_limit"]
    if limit is None:
        return
    used = await db.scalar(
        select(func.count(Generation.id)).where(
            Generation.user_id == uid, Generation.created_at >= _start
        )
    )
    used = int(used or 0)
    if used >= limit:
        raise ApiError(
            402,
            "QUOTA_EXCEEDED",
            "Monthly tailored-resume generation limit reached.",
            details={
                "metric": "monthly_generation_limit",
                "limit": limit,
                "used": used,
                "reset_at": _iso(reset),
                "upgrade": "Upgrade your plan or ask an admin for a quota override.",
            },
        )


async def enforce_application_quota(db: AsyncSession, user: User) -> None:
    uid = str(user.id)
    now = _now()
    start, reset = _month_bounds(now)
    limits = await resolve_limits(db, uid)
    limit = limits["monthly_application_limit"]
    if limit is None:
        return
    used = await db.scalar(
        select(func.count(Application.id)).where(
            Application.user_id == uid, Application.created_at >= start
        )
    )
    used = int(used or 0)
    if used >= limit:
        raise ApiError(
            402,
            "QUOTA_EXCEEDED",
            "Monthly application limit reached.",
            details={
                "metric": "monthly_application_limit",
                "limit": limit,
                "used": used,
                "reset_at": _iso(reset),
                "upgrade": "Upgrade your plan or ask an admin for a quota override.",
            },
        )


async def enforce_daily_batch_cap(db: AsyncSession, user: User) -> None:
    uid = str(user.id)
    now = _now()
    start, reset = _day_bounds(now)
    limits = await resolve_limits(db, uid)
    limit = limits["daily_batch_limit"]
    if limit is None:
        return
    used = await db.scalar(
        select(func.count(Batch.id)).where(Batch.user_id == uid, Batch.created_at >= start)
    )
    used = int(used or 0)
    if used >= limit:
        raise ApiError(
            402,
            "QUOTA_EXCEEDED",
            "Daily batch limit reached.",
            details={
                "metric": "daily_batch_limit",
                "limit": limit,
                "used": used,
                "reset_at": _iso(reset),
                "upgrade": "Try again tomorrow, or ask an admin for a quota override.",
            },
        )
