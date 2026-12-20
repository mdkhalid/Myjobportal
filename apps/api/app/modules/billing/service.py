from typing import Any, Optional
from datetime import datetime, timezone, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.schemas import Plan, PlanCreate, PlanUpdate, Invoice, InvoiceCreate, WebhookEvent, UserQuota


class BillingService:
    """Service layer for billing and subscription management."""

    @staticmethod
    async def create_plan(db: Any, plan_in: PlanCreate) -> Plan:
        """Create a new subscription plan."""
        plan = Plan(**plan_in.dict())
        # In a real implementation, this would persist to the database
        return plan

    @staticmethod
    async def get_plan(db: Any, plan_id: str) -> Optional[Plan]:
        """Get a plan by ID."""
        # In a real implementation, this would query the database
        return None

    @staticmethod
    async def update_plan(db: Any, plan_id: str, plan_in: PlanUpdate) -> Optional[Plan]:
        """Update a subscription plan."""
        # In a real implementation, this would update the database record
        plan = await BillingService.get_plan(db, plan_id)
        if plan:
            update_data = plan_in.dict(exclude_unset=True)
            for field, value in update_data.items():
                setattr(plan, field, value)
        return plan

    @staticmethod
    async def create_invoice(db: Any, invoice_in: InvoiceCreate) -> Invoice:
        """Create a new invoice."""
        invoice = Invoice(
            **invoice_in.dict(),
            created_at=datetime.now(timezone.utc),
        )
        # In a real implementation, this would persist to the database
        return invoice

    @staticmethod
    async def get_user_quota(db: Any, user_id: str, plan_id: str) -> UserQuota:
        """Get user quota information based on their plan."""
        # Default quota values - in production, these would come from the plan
        monthly_applications = 300  # default from F-ADM-03
        monthly_generations = 0
        monthly_budget_used = 0.0
        monthly_budget_limit = 50.0  # default from F-ADM-03
        trial_remaining_days = 0
        trial_allowed = False

        return UserQuota(
            user_id=user_id,
            monthly_applications=monthly_applications,
            monthly_generations=monthly_generations,
            monthly_budget_used=monthly_budget_used,
            monthly_budget_limit=monthly_budget_limit,
            plan_id=plan_id,
            trial_remaining_days=trial_remaining_days,
            trial_allowed=trial_allowed,
        )

    @staticmethod
    async def check_application_limit(
        db: Any, user_id: str, plan_id: str
    ) -> dict[str, Any]:
        """Check if user can submit another application within their quota/budget."""
        quota = await BillingService.get_user_quota(db, user_id, plan_id)

        # Check application limit (default 300 per month from F-ADM-03)
        applications_submitted = quota.monthly_applications  # would be tracked per user per month
        applications_remaining = quota.quota_monthly_applications - applications_submitted

        # Check budget limit (default $50 per month from F-ADM-03)
        budget_used = quota.monthly_budget_used  # would be tracked per user per month
        budget_remaining = quota.quota_monthly_budget_usd - budget_used
        budget_exceeded = budget_remaining < 0

        return {
            "can_apply": applications_submitted < quota.quota_monthly_applications
            and not budget_exceeded,
            "applications_remaining": max(0, applications_remaining),
            "budget_remaining": max(0.0, budget_remaining),
            "budget_exceeded": budget_exceeded,
            "quota": quota,
        }

    @staticmethod
    async def record_application(
        db: Any, user_id: str, plan_id: str, cost_usd: float = 1.0
    ) -> dict[str, Any]:
        """Record an application submission and update quota/budget."""
        quota = await BillingService.get_user_quota(db, user_id, plan_id)

        # Update application count
        quota.monthly_applications += 1

        # Update budget usage (each application costs $1 by default)
        quota.monthly_budget_used += cost_usd

        return {
            "monthly_applications_submitted": quota.monthly_applications,
            "monthly_budget_remaining": quota.quota_monthly_budget_usd - quota.monthly_budget_used,
            "budget_exceeded": quota.monthly_budget_used > quota.quota_monthly_budget_usd,
        }

    @staticmethod
    async def handle_webhook(db: Any, event: WebhookEvent) -> dict[str, Any]:
        """Handle a billing webhook event."""
        # In a real implementation, this would process the event
        # based on the event type (invoice.created, invoice.paid, etc.)
        return {
            "event": event.event,
            "status": event.data.get("status", "unknown"),
            "processed_at": datetime.now(timezone.utc).isoformat(),
        }