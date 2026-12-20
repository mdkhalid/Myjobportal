from typing import Any, Optional, List
from datetime import datetime
from pydantic import BaseModel, Field


class Plan(BaseModel):
    """Subscription plan configuration."""
    id: str
    name: str
    description: str = ""
    price_monthly: float = 0.0
    price_annual: float = 0.0
    features: List[str] = Field(default_factory=list)
    quota_monthly_applications: int = 0
    quota_monthly_generations: int = 0
    quota_monthly_budget_usd: float = 0.0
    trial_period_days: int = 0
    trial_allowed: bool = False
    sort_order: int = 0
    active: bool = True


class PlanCreate(BaseModel):
    """Create a new subscription plan."""
    name: str
    description: str = ""
    price_monthly: float = 0.0
    price_annual: float = 0.0
    features: List[str] = Field(default_factory=list)
    quota_monthly_applications: int = 0
    quota_monthly_generations: int = 0
    quota_monthly_budget_usd: float = 0.0
    trial_period_days: int = 0
    trial_allowed: bool = False
    active: bool = True


class PlanUpdate(BaseModel):
    """Update a subscription plan."""
    name: Optional[str] = None
    description: Optional[str] = None
    price_monthly: Optional[float] = None
    price_annual: Optional[float] = None
    features: Optional[List[str]] = None
    quota_monthly_applications: Optional[int] = None
    quota_monthly_generations: Optional[int] = None
    quota_monthly_budget_usd: Optional[float] = None
    trial_period_days: Optional[int] = None
    trial_allowed: Optional[bool] = None
    active: Optional[bool] = None


class Invoice(BaseModel):
    """Invoice record."""
    id: str
    user_id: str
    plan_id: str
    status: str = "pending"  # pending, paid, failed, refunded
    period_start: datetime
    period_end: datetime
    amount: float
    currency: str = "usd"
    status_url: Optional[str] = None
    created_at: datetime
    paid_at: Optional[datetime] = None


class InvoiceCreate(BaseModel):
    """Create an invoice."""
    user_id: str
    plan_id: str
    period_start: datetime
    period_end: datetime
    amount: float
    currency: str = "usd"


class WebhookEvent(BaseModel):
    """Billing webhook event."""
    id: str
    event: str  # "invoice.created", "invoice.paid", "invoice.failed", etc.
    data: dict
    created_at: datetime


class UserQuota(BaseModel):
    """User quota information."""
    user_id: str
    monthly_applications: int = 0
    monthly_generations: int = 0
    monthly_budget_used: float = 0.0
    monthly_budget_limit: float = 0.0
    plan_id: str
    trial_remaining_days: int = 0
    trial_allowed: bool = False