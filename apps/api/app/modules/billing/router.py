"""Billing API (Phase 4).

Three surfaces: user read endpoints under ``/billing``, admin management
under ``/admin/billing``, and a secret-guarded webhook receiver. All require
authentication; management endpoints additionally require the admin role.
"""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import User
from app.db.session import get_db
from app.modules.billing.schemas import (
    ApplicationLimitOut,
    ApplicationRecordRequest,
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
from app.modules.billing.service import (
    assign_subscription,
    check_application_limit,
    create_invoice,
    create_plan,
    get_invoice,
    get_plan,
    get_subscription,
    get_user_quota,
    handle_webhook,
    list_invoices,
    list_plans,
    patch_invoice,
    record_application,
    update_plan,
)
from app.modules.portals.service import require_admin
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/billing", tags=["billing"])
admin_router = APIRouter(prefix="/admin/billing", tags=["billing-admin"])
webhook_router = APIRouter(prefix="/billing", tags=["billing-webhooks"])


def _admin_dependency(current_user: User = Depends(get_current_user_obj)) -> User:
    require_admin(current_user)
    return current_user


# Admin-wide reads (e.g. invoices) need the same guard as the write services.
admin_router.dependencies.append(Depends(_admin_dependency))


# --- User-facing ----------------------------------------------------------


@router.get("/plans", response_model=list[Plan])
async def list_plans_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[Plan]:
    return await list_plans(db)


@router.get("/plans/{plan_id}", response_model=Plan)
async def get_plan_endpoint(
    plan_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> Plan:
    plan = await get_plan(db, plan_id)
    if plan is None:
        raise ApiError(404, "NOT_FOUND", "Plan not found.")
    return plan


@router.get("/me/quota", response_model=UserQuota)
async def get_my_quota_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> UserQuota:
    return await get_user_quota(db, str(current_user.id))


@router.post("/me/check-limit", response_model=ApplicationLimitOut)
async def check_my_limit_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ApplicationLimitOut:
    return await check_application_limit(db, str(current_user.id))


@router.post("/me/applications")
async def record_my_application_endpoint(
    payload: ApplicationRecordRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, Any]:
    return await record_application(
        db,
        str(current_user.id),
        cost_usd=payload.cost_usd,
        applications=payload.applications,
    )


@router.get("/me/invoices", response_model=list[Invoice])
async def list_my_invoices_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[Invoice]:
    return await list_invoices(db, current_user, limit=limit)


@router.get("/me/invoices/{invoice_id}", response_model=Invoice)
async def get_my_invoice_endpoint(
    invoice_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> Invoice:
    return await get_invoice(db, current_user, invoice_id)


# --- Admin management -----------------------------------------------------


@admin_router.post("/plans", status_code=201, response_model=Plan)
async def create_plan_endpoint(
    payload: PlanCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> Plan:
    return await create_plan(db, current_user, payload)


@admin_router.put("/plans/{plan_id}", response_model=Plan)
async def update_plan_endpoint(
    plan_id: str,
    payload: PlanUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> Plan:
    return await update_plan(db, current_user, plan_id, payload)


@admin_router.get("/users/{user_id}/subscription", response_model=SubscriptionOut)
async def get_subscription_endpoint(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> SubscriptionOut:
    subscription = await get_subscription(db, user_id)
    if subscription is None:
        raise ApiError(404, "NOT_FOUND", "Subscription not found.")
    return subscription


@admin_router.post("/users/{user_id}/subscription", response_model=SubscriptionOut)
async def assign_subscription_endpoint(
    user_id: str,
    payload: SubscriptionCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> SubscriptionOut:
    return await assign_subscription(db, current_user, user_id, payload)


@admin_router.get("/users/{user_id}/quota", response_model=UserQuota)
async def get_user_quota_endpoint(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> UserQuota:
    return await get_user_quota(db, user_id)


@admin_router.post("/invoices", status_code=201, response_model=Invoice)
async def create_invoice_endpoint(
    payload: InvoiceCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> Invoice:
    return await create_invoice(db, current_user, payload)


@admin_router.get("/invoices", response_model=list[Invoice])
async def list_invoices_endpoint(
    user_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[Invoice]:
    return await list_invoices(db, current_user, user_id=user_id, limit=limit)


@admin_router.patch("/invoices/{invoice_id}", response_model=Invoice)
async def patch_invoice_endpoint(
    invoice_id: str,
    payload: InvoicePatch,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> Invoice:
    return await patch_invoice(db, current_user, invoice_id, payload)


# --- Provider webhook -----------------------------------------------------


def _verify_webhook_secret(
    x_billing_secret: str | None = Header(default=None, alias="X-Billing-Secret"),
) -> None:
    configured = get_settings().billing_webhook_secret
    if not configured:
        raise ApiError(
            503,
            "BILLING_WEBHOOK_NOT_CONFIGURED",
            "Billing webhook secret is not configured.",
        )
    if not x_billing_secret or not hmac.compare_digest(x_billing_secret, configured):
        raise ApiError(401, "UNAUTHORIZED", "Invalid billing webhook secret.")


@webhook_router.post(
    "/webhooks", response_model=WebhookEvent, dependencies=[Depends(_verify_webhook_secret)]
)
async def handle_webhook_endpoint(
    payload: WebhookEventCreate,
    db: AsyncSession = Depends(get_db),
) -> WebhookEvent:
    return await handle_webhook(db, payload)
