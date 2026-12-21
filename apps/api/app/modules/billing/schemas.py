"""Billing DTOs (Phase 4).

Output models use ISO-8601 strings for timestamps, matching the other
modules' read models. A quota value of ``0`` means *unlimited* (a free tier
can exist without a separate flag); ``None`` in an output means "no plan
assigned" or "unlimited" depending on the field name.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _OutModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Plan(_OutModel):
    """Subscription plan configuration."""

    id: str
    name: str
    description: str = ""
    price_monthly: float = 0.0
    price_annual: float = 0.0
    features: list[str] = Field(default_factory=list)
    quota_monthly_applications: int = 0
    quota_monthly_generations: int = 0
    quota_monthly_budget_usd: float = 0.0
    trial_period_days: int = 0
    trial_allowed: bool = False
    sort_order: int = 0
    active: bool = True
    created_at: str | None = None
    updated_at: str | None = None


class PlanCreate(BaseModel):
    """Create a new subscription plan."""

    name: str = Field(min_length=1, max_length=100)
    description: str = ""
    price_monthly: float = Field(default=0.0, ge=0)
    price_annual: float = Field(default=0.0, ge=0)
    features: list[str] = Field(default_factory=list)
    quota_monthly_applications: int = Field(default=0, ge=0)
    quota_monthly_generations: int = Field(default=0, ge=0)
    quota_monthly_budget_usd: float = Field(default=0.0, ge=0)
    trial_period_days: int = Field(default=0, ge=0)
    trial_allowed: bool = False
    sort_order: int = 0
    active: bool = True

    @model_validator(mode="after")
    def _check_trial(self) -> PlanCreate:
        if self.trial_period_days and not self.trial_allowed:
            raise ValueError("trial_allowed must be true when trial_period_days > 0")
        return self


class PlanUpdate(BaseModel):
    """Partial update of a subscription plan."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    price_monthly: float | None = Field(default=None, ge=0)
    price_annual: float | None = Field(default=None, ge=0)
    features: list[str] | None = None
    quota_monthly_applications: int | None = Field(default=None, ge=0)
    quota_monthly_generations: int | None = Field(default=None, ge=0)
    quota_monthly_budget_usd: float | None = Field(default=None, ge=0)
    trial_period_days: int | None = Field(default=None, ge=0)
    trial_allowed: bool | None = None
    sort_order: int | None = None
    active: bool | None = None


class Invoice(_OutModel):
    """Invoice record."""

    id: str
    user_id: str
    plan_id: str
    external_id: str | None = None
    status: str
    period_start: str
    period_end: str
    amount: float
    currency: str = "usd"
    status_url: str | None = None
    created_at: str
    paid_at: str | None = None


class InvoiceCreate(BaseModel):
    """Create an invoice for a user's plan period."""

    user_id: str
    plan_id: str
    period_start: datetime
    period_end: datetime
    amount: float = Field(gt=0)
    currency: str = Field(default="usd", min_length=3, max_length=8)
    external_id: str | None = Field(default=None, max_length=128)
    status_url: str | None = None

    @model_validator(mode="after")
    def _check_period(self) -> InvoiceCreate:
        if self.period_end <= self.period_start:
            raise ValueError("period_end must be after period_start")
        return self


class InvoicePatch(BaseModel):
    """Update an invoice's payment status (used by webhooks/admins)."""

    status: Literal["pending", "paid", "failed", "refunded"]
    status_url: str | None = None


class ApplicationRecordRequest(BaseModel):
    """Body for recording a submitted application against a plan."""

    cost_usd: float = Field(default=1.0, ge=0)
    applications: int = Field(default=1, ge=1)


class WebhookEventCreate(BaseModel):
    """Inbound billing webhook delivery."""

    event: str = Field(min_length=1, max_length=64)
    data: dict[str, Any] = Field(default_factory=dict)
    external_id: str | None = Field(default=None, max_length=128)


class WebhookEvent(_OutModel):
    """Persisted webhook delivery with its processing outcome."""

    id: str
    event: str
    external_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    status: str
    error: str | None = None
    created_at: str
    processed_at: str | None = None


class SubscriptionCreate(BaseModel):
    """Assign (or replace) a user's plan."""

    plan_id: str
    status: Literal["active", "trial"] = "active"
    current_period_end: datetime | None = None


class SubscriptionOut(_OutModel):
    """A user's current plan assignment."""

    user_id: str
    plan_id: str
    plan_name: str | None = None
    status: str
    trial_ends_at: str | None = None
    current_period_start: str
    current_period_end: str | None = None
    created_at: str


class UserQuota(BaseModel):
    """Effective plan quotas and this month's usage for one user."""

    user_id: str
    plan_id: str | None = None
    plan_name: str | None = None
    subscription_status: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    # Plan limits: 0 == unlimited; None == no plan assigned.
    quota_monthly_applications: int | None = None
    quota_monthly_generations: int | None = None
    quota_monthly_budget_usd: float | None = None
    monthly_applications_used: int = 0
    monthly_generations_used: int = 0
    monthly_budget_used: float = 0.0
    applications_remaining: int | None = None
    generations_remaining: int | None = None
    budget_remaining: float | None = None
    trial_remaining_days: int = 0
    trial_allowed: bool = False


class ApplicationLimitOut(BaseModel):
    """Result of the pre-application quota/budget check."""

    can_apply: bool
    applications_remaining: int | None = None
    budget_remaining: float | None = None
    budget_exceeded: bool = False
    reason: str | None = None
    quota: UserQuota
