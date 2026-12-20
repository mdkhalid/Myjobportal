from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.schemas import (
    Plan,
    PlanCreate,
    PlanUpdate,
    Invoice,
    InvoiceCreate,
    WebhookEvent,
    UserQuota,
)
from app.modules.billing.service import BillingService

from app.core.database import get_db

router = APIRouter(prefix="/billing", tags=["billing"])


@router.post("/plans/", response_model=Plan)
async def create_plan(
    *,
    db: AsyncSession = Depends(get_db),
    plan_in: PlanCreate,
) -> Plan:
    """Create a new subscription plan."""
    plan = await BillingService.create_plan(db, plan_in)
    return plan


@router.get("/plans/{plan_id}", response_model=Plan)
async def get_plan(
    *,
    db: AsyncSession = Depends(get_db),
    plan_id: str,
) -> Plan:
    """Get a plan by ID."""
    plan = await BillingService.get_plan(db, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    return plan


@router.put("/plans/{plan_id}", response_model=Plan)
async def update_plan(
    *,
    db: AsyncSession = Depends(get_db),
    plan_id: str,
    plan_in: PlanUpdate,
) -> Plan:
    """Update a subscription plan."""
    plan = await BillingService.update_plan(db, plan_id, plan_in)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    return plan


@router.post("/invoices/", response_model=Invoice)
async def create_invoice(
    *,
    db: AsyncSession = Depends(get_db),
    invoice_in: InvoiceCreate,
) -> Invoice:
    """Create a new invoice."""
    invoice = await BillingService.create_invoice(db, invoice_in)
    return invoice


@router.get("/users/{user_id}/quota", response_model=UserQuota)
async def get_user_quota(
    *,
    db: AsyncSession = Depends(get_db),
    user_id: str,
    plan_id: str,
) -> UserQuota:
    """Get user quota information."""
    quota = await BillingService.get_user_quota(db, user_id, plan_id)
    return quota


@router.post(
    "/users/{user_id}/check-limit",
    response_model=dict[str, Any],
)
async def check_application_limit(
    *,
    db: AsyncSession = Depends(get_db),
    user_id: str,
    plan_id: str,
) -> dict[str, Any]:
    """Check if user can submit another application within their quota/budget."""
    result = await BillingService.check_application_limit(db, user_id, plan_id)
    return result


@router.post(
    "/users/{user_id}/record-application",
    response_model=dict[str, Any],
)
async def record_application(
    *,
    db: AsyncSession = Depends(get_db),
    user_id: str,
    plan_id: str,
    cost_usd: float = 1.0,
) -> dict[str, Any]:
    """Record an application submission and update quota/budget."""
    result = await BillingService.record_application(db, user_id, plan_id, cost_usd)
    return result


@router.post("/webhooks/", response_model=WebhookEvent)
async def handle_webhook(
    *,
    db: AsyncSession = Depends(get_db),
    webhook_in: WebhookEvent,
) -> WebhookEvent:
    """Handle a billing webhook event."""
    result = await BillingService.handle_webhook(db, webhook_in)
    return webhook_in