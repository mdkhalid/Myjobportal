"""Billing/subscription service (Phase 4).

Plans are a global catalog; a subscription assigns a plan to a user; monthly
usage rows hold counters; invoices and webhook deliveries are persisted for
audit. Quota limits of ``0`` on a plan mean unlimited, and a user without a
subscription falls back to the global settings used by F-GEN-08/F-ADM-03 so
enabling billing is not a breaking change.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import (
    BillingInvoice,
    BillingPlan,
    BillingQuotaUsage,
    BillingSubscription,
    BillingWebhookEvent,
    User,
)
from app.db.session import set_user_context
from app.modules.admin.audit import record_audit
from app.modules.billing.schemas import (
    ApplicationLimitOut,
    Invoice,
    InvoiceCreate,
    InvoicePatch,
    Plan,
    PlanCreate,
    PlanUpdate,
    SubscriptionCreate,
    SubscriptionOut,
    UserQuota,
    WebhookEvent,
    WebhookEventCreate,
)
from app.modules.portals.service import require_admin


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _month_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_start = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    return start, next_start


def _positive_int_or_none(value: int) -> int | None:
    return value if value > 0 else None


def _positive_float_or_none(value: float) -> float | None:
    return value if value > 0 else None


def _is_admin(actor: User) -> bool:
    role = actor.role.value if hasattr(actor.role, "value") else actor.role
    return role == "admin"


def _plan_out(row: BillingPlan) -> Plan:
    return Plan(
        id=str(row.id),
        name=row.name,
        description=row.description,
        price_monthly=row.price_monthly,
        price_annual=row.price_annual,
        features=list(row.features or []),
        quota_monthly_applications=row.quota_monthly_applications,
        quota_monthly_generations=row.quota_monthly_generations,
        quota_monthly_budget_usd=row.quota_monthly_budget_usd,
        trial_period_days=row.trial_period_days,
        trial_allowed=row.trial_allowed,
        sort_order=row.sort_order,
        active=row.active,
        created_at=_iso(row.created_at),
        updated_at=_iso(row.updated_at),
    )


def _invoice_out(row: BillingInvoice) -> Invoice:
    return Invoice(
        id=str(row.id),
        user_id=str(row.user_id),
        plan_id=str(row.plan_id),
        external_id=row.external_id,
        status=row.status,
        period_start=_iso(row.period_start) or "",
        period_end=_iso(row.period_end) or "",
        amount=row.amount,
        currency=row.currency,
        status_url=row.status_url,
        created_at=_iso(row.created_at) or "",
        paid_at=_iso(row.paid_at),
    )


def _webhook_out(row: BillingWebhookEvent) -> WebhookEvent:
    return WebhookEvent(
        id=str(row.id),
        event=row.event,
        external_id=row.external_id,
        data=dict(row.data or {}),
        status=row.status,
        error=row.error,
        created_at=_iso(row.created_at) or "",
        processed_at=_iso(row.processed_at),
    )


def _subscription_out(row: BillingSubscription, plan: BillingPlan | None) -> SubscriptionOut:
    return SubscriptionOut(
        user_id=str(row.user_id),
        plan_id=str(row.plan_id),
        plan_name=plan.name if plan else None,
        status=row.status,
        trial_ends_at=_iso(row.trial_ends_at),
        current_period_start=_iso(row.current_period_start) or "",
        current_period_end=_iso(row.current_period_end),
        created_at=_iso(row.created_at) or "",
    )


async def _plan_or_404(db: AsyncSession, plan_id: str) -> BillingPlan:
    plan = await db.get(BillingPlan, str(plan_id))
    if plan is None:
        raise ApiError(404, "NOT_FOUND", "Plan not found.")
    return plan


async def _usage_row(
    db: AsyncSession, user_id: str, now: datetime
) -> BillingQuotaUsage:
    start, end = _month_bounds(now)
    row = await db.scalar(
        select(BillingQuotaUsage).where(
            BillingQuotaUsage.user_id == str(user_id),
            BillingQuotaUsage.period_start == start,
        )
    )
    if row is None:
        row = BillingQuotaUsage(
            user_id=str(user_id), period_start=start, period_end=end
        )
        db.add(row)
        await db.flush()
    return row


# --- Plan catalog ---------------------------------------------------------


async def list_plans(db: AsyncSession, *, active_only: bool = False) -> list[Plan]:
    stmt = select(BillingPlan)
    if active_only:
        stmt = stmt.where(BillingPlan.active.is_(True))
    stmt = stmt.order_by(BillingPlan.sort_order.asc(), BillingPlan.name.asc())
    return [_plan_out(row) for row in (await db.scalars(stmt)).all()]


async def get_plan(db: AsyncSession, plan_id: str) -> Plan | None:
    row = await db.get(BillingPlan, str(plan_id))
    return _plan_out(row) if row is not None else None


async def create_plan(db: AsyncSession, actor: User, plan_in: PlanCreate) -> Plan:
    require_admin(actor)
    row = BillingPlan(**plan_in.model_dump())
    db.add(row)
    await db.flush()
    await record_audit(
        db,
        actor_id=str(actor.id),
        action="billing.plan.created",
        entity="billing_plan",
        entity_id=str(row.id),
        metadata={"name": row.name, "price_monthly": row.price_monthly},
    )
    await db.commit()
    await db.refresh(row)
    return _plan_out(row)


async def update_plan(
    db: AsyncSession, actor: User, plan_id: str, plan_in: PlanUpdate
) -> Plan:
    require_admin(actor)
    row = await _plan_or_404(db, plan_id)
    updates = plan_in.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(row, field, value)
    await record_audit(
        db,
        actor_id=str(actor.id),
        action="billing.plan.updated",
        entity="billing_plan",
        entity_id=str(row.id),
        metadata={"fields": sorted(updates)},
    )
    await db.commit()
    await db.refresh(row)
    return _plan_out(row)


# --- Subscription + quota -------------------------------------------------


async def get_subscription(db: AsyncSession, user_id: str) -> SubscriptionOut | None:
    row = await db.get(BillingSubscription, str(user_id))
    if row is None:
        return None
    plan = await db.get(BillingPlan, str(row.plan_id))
    return _subscription_out(row, plan)


async def assign_subscription(
    db: AsyncSession, actor: User, user_id: str, payload: SubscriptionCreate
) -> SubscriptionOut:
    require_admin(actor)
    plan = await _plan_or_404(db, payload.plan_id)
    if not plan.active:
        raise ApiError(409, "CONFLICT", "Cannot subscribe to an inactive plan.")
    target = await db.get(User, str(user_id))
    if target is None:
        raise ApiError(404, "NOT_FOUND", "User not found.")

    now = _now()
    row = await db.get(BillingSubscription, str(user_id))
    if row is None:
        row = BillingSubscription(user_id=str(user_id), plan_id=str(plan.id))
        db.add(row)
    row.plan_id = str(plan.id)
    row.status = payload.status
    row.current_period_start = now
    row.current_period_end = payload.current_period_end
    row.trial_ends_at = (
        now + timedelta(days=plan.trial_period_days)
        if payload.status == "trial" and plan.trial_period_days > 0
        else None
    )
    await record_audit(
        db,
        actor_id=str(actor.id),
        action="billing.subscription.assigned",
        entity="billing_subscription",
        entity_id=str(user_id),
        metadata={"plan_id": str(plan.id), "status": payload.status},
    )
    await db.commit()
    await db.refresh(row)
    return _subscription_out(row, plan)


async def get_user_quota(db: AsyncSession, user_id: str) -> UserQuota:
    """Resolve effective plan limits and this month's usage for a user."""
    now = _now()
    start, end = _month_bounds(now)
    subscription = await db.get(BillingSubscription, str(user_id))
    plan = await db.get(BillingPlan, str(subscription.plan_id)) if subscription else None
    usage = await db.scalar(
        select(BillingQuotaUsage).where(
            BillingQuotaUsage.user_id == str(user_id),
            BillingQuotaUsage.period_start == start,
        )
    )

    settings = get_settings()
    if plan is not None:
        app_limit = _positive_int_or_none(plan.quota_monthly_applications)
        gen_limit = _positive_int_or_none(plan.quota_monthly_generations)
        budget_limit = _positive_float_or_none(plan.quota_monthly_budget_usd)
        trial_allowed = plan.trial_allowed
        trial_remaining = 0
        if subscription is not None and subscription.trial_ends_at is not None:
            trial_remaining = max(0, (subscription.trial_ends_at - now).days)
    else:
        app_limit = _positive_int_or_none(settings.monthly_application_limit)
        gen_limit = _positive_int_or_none(settings.monthly_generation_limit)
        budget_limit = _positive_float_or_none(settings.monthly_budget_usd)
        trial_allowed = False
        trial_remaining = 0

    apps_used = int(usage.applications_used) if usage else 0
    gens_used = int(usage.generations_used) if usage else 0
    budget_used = float(usage.budget_used_usd) if usage else 0.0

    return UserQuota(
        user_id=str(user_id),
        plan_id=str(plan.id) if plan else None,
        plan_name=plan.name if plan else None,
        subscription_status=subscription.status if subscription else None,
        period_start=_iso(start),
        period_end=_iso(end),
        quota_monthly_applications=app_limit,
        quota_monthly_generations=gen_limit,
        quota_monthly_budget_usd=budget_limit,
        monthly_applications_used=apps_used,
        monthly_generations_used=gens_used,
        monthly_budget_used=budget_used,
        applications_remaining=(
            max(0, app_limit - apps_used) if app_limit is not None else None
        ),
        generations_remaining=(
            max(0, gen_limit - gens_used) if gen_limit is not None else None
        ),
        budget_remaining=(
            round(max(0.0, budget_limit - budget_used), 2) if budget_limit is not None else None
        ),
        trial_remaining_days=trial_remaining,
        trial_allowed=trial_allowed,
    )


async def check_application_limit(db: AsyncSession, user_id: str) -> ApplicationLimitOut:
    """Pre-application guard: remaining quota and budget for this month."""
    quota = await get_user_quota(db, user_id)
    reason: str | None = None
    if quota.applications_remaining is not None and quota.applications_remaining <= 0:
        reason = "APPLICATION_LIMIT_EXCEEDED"
    elif quota.budget_remaining is not None and quota.budget_remaining <= 0:
        reason = "BUDGET_EXCEEDED"
    return ApplicationLimitOut(
        can_apply=reason is None,
        applications_remaining=quota.applications_remaining,
        budget_remaining=quota.budget_remaining,
        budget_exceeded=reason == "BUDGET_EXCEEDED",
        reason=reason,
        quota=quota,
    )


async def record_application(
    db: AsyncSession, user_id: str, *, cost_usd: float = 1.0, applications: int = 1
) -> dict[str, Any]:
    """Record an application submission against the current month's usage.

    Enforcement belongs in :func:`check_application_limit` before the
    submission; this call records what happened and reports overspend rather
    than raising after an application has already been created.
    """
    row = await _usage_row(db, user_id, _now())
    row.applications_used += applications
    row.budget_used_usd += cost_usd
    await db.commit()
    quota = await get_user_quota(db, user_id)
    return {
        "applications_used": quota.monthly_applications_used,
        "budget_used_usd": quota.monthly_budget_used,
        "budget_remaining": quota.budget_remaining,
        "budget_exceeded": (
            quota.quota_monthly_budget_usd is not None
            and quota.monthly_budget_used > quota.quota_monthly_budget_usd
        ),
    }


async def record_generation(
    db: AsyncSession, user_id: str, *, cost_usd: float = 0.0
) -> dict[str, Any]:
    """Record a generation (cost is $0 for the deterministic local provider)."""
    row = await _usage_row(db, user_id, _now())
    row.generations_used += 1
    row.budget_used_usd += cost_usd
    await db.commit()
    quota = await get_user_quota(db, user_id)
    return {
        "generations_used": quota.monthly_generations_used,
        "budget_used_usd": quota.monthly_budget_used,
    }


# --- Invoices -------------------------------------------------------------


async def create_invoice(db: AsyncSession, actor: User, payload: InvoiceCreate) -> Invoice:
    require_admin(actor)
    await _plan_or_404(db, payload.plan_id)
    target = await db.get(User, str(payload.user_id))
    if target is None:
        raise ApiError(404, "NOT_FOUND", "User not found.")
    if payload.external_id:
        existing = await db.scalar(
            select(BillingInvoice).where(BillingInvoice.external_id == payload.external_id)
        )
        if existing is not None:
            raise ApiError(409, "CONFLICT", "Invoice with this external_id already exists.")
    data = payload.model_dump()
    data["period_start"] = payload.period_start
    data["period_end"] = payload.period_end
    row = BillingInvoice(**data)
    db.add(row)
    await record_audit(
        db,
        actor_id=str(actor.id),
        action="billing.invoice.created",
        entity="billing_invoice",
        entity_id=str(row.id),
        metadata={"user_id": str(payload.user_id), "amount": payload.amount},
    )
    await db.commit()
    await db.refresh(row)
    return _invoice_out(row)


async def list_invoices(
    db: AsyncSession, actor: User, *, user_id: str | None = None, limit: int = 50
) -> list[Invoice]:
    stmt = select(BillingInvoice)
    is_admin = _is_admin(actor)
    if not is_admin:
        stmt = stmt.where(BillingInvoice.user_id == str(actor.id))
    elif user_id:
        stmt = stmt.where(BillingInvoice.user_id == str(user_id))
    stmt = stmt.order_by(BillingInvoice.created_at.desc()).limit(limit)
    return [_invoice_out(row) for row in (await db.scalars(stmt)).all()]


async def get_invoice(db: AsyncSession, actor: User, invoice_id: str) -> Invoice:
    row = await db.get(BillingInvoice, str(invoice_id))
    is_admin = _is_admin(actor)
    if row is None or (not is_admin and str(row.user_id) != str(actor.id)):
        raise ApiError(404, "NOT_FOUND", "Invoice not found.")
    return _invoice_out(row)


async def patch_invoice(
    db: AsyncSession, actor: User, invoice_id: str, patch: InvoicePatch
) -> Invoice:
    require_admin(actor)
    row = await db.get(BillingInvoice, str(invoice_id))
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Invoice not found.")
    row.status = patch.status
    if patch.status_url is not None:
        row.status_url = patch.status_url
    if patch.status == "paid" and row.paid_at is None:
        row.paid_at = _now()
    await record_audit(
        db,
        actor_id=str(actor.id),
        action="billing.invoice.updated",
        entity="billing_invoice",
        entity_id=str(row.id),
        metadata={"status": patch.status},
    )
    await db.commit()
    await db.refresh(row)
    return _invoice_out(row)


# --- Webhooks -------------------------------------------------------------


_STATUS_BY_EVENT = {
    "invoice.paid": "paid",
    "invoice.failed": "failed",
    "invoice.refunded": "refunded",
    "invoice.created": "pending",
}


async def handle_webhook(db: AsyncSession, payload: WebhookEventCreate) -> WebhookEvent:
    """Persist a webhook delivery and apply its invoice status transition.

    Redeliveries with the same ``external_id`` return the original event
    without re-applying the transition, making the endpoint idempotent.
    """
    if payload.external_id:
        existing = await db.scalar(
            select(BillingWebhookEvent).where(
                BillingWebhookEvent.external_id == payload.external_id
            )
        )
        if existing is not None:
            return _webhook_out(existing)

    now = _now()
    row = BillingWebhookEvent(
        event=payload.event,
        external_id=payload.external_id,
        data=payload.data,
        status="processed",
        processed_at=now,
    )
    error: str | None = None
    status = _STATUS_BY_EVENT.get(payload.event)
    if status is None:
        row.status = "ignored"
        error = f"Unsupported event: {payload.event}"
    else:
        invoice_id = (
            payload.data.get("invoice_id")
            or payload.data.get("invoice_external_id")
            or payload.data.get("external_id")
        )
        invoice = await db.get(BillingInvoice, str(invoice_id)) if invoice_id else None
        if invoice is None:
            row.status = "ignored"
            error = "Invoice not found for webhook event."
        else:
            # Webhooks are unauthenticated as a user; scope this write to the
            # invoice owner so it also works under the non-owner app role/RLS.
            await set_user_context(db, str(invoice.user_id))
            invoice.status = status
            if status == "paid" and invoice.paid_at is None:
                invoice.paid_at = now
    row.error = error
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _webhook_out(row)
