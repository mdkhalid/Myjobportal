from __future__ import annotations

from pydantic import BaseModel, Field


class QuotaMetric(BaseModel):
    limit: int | None = None
    used: int
    remaining: int | None = None
    percent: float | None = None
    warning: bool = False
    exceeded: bool = False
    period: str
    reset_at: str | None = None


class UsageTotals(BaseModel):
    generations: int = 0
    generations_succeeded: int = 0
    agent_runs: int = 0
    applications: int = 0
    batches: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0


class UsagePoint(BaseModel):
    date: str
    generations: int = 0
    agent_runs: int = 0
    applications: int = 0
    cost_usd: float = 0.0


class UsageMeOut(BaseModel):
    period: dict[str, str | None]
    totals: UsageTotals
    quotas: dict[str, QuotaMetric]
    daily: list[UsagePoint] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class UsageModelBreakdown(BaseModel):
    model: str
    generations: int = 0
    agent_runs: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0


class UsagePurposeBreakdown(BaseModel):
    purpose: str
    kind: str
    count: int = 0
    cost_usd: float = 0.0


class TopUserUsage(BaseModel):
    user_id: str
    email: str | None = None
    generations: int = 0
    cost_usd: float = 0.0


class QuotaOverrideOut(BaseModel):
    user_id: str
    email: str | None = None
    overrides: dict[str, int | None] = Field(default_factory=dict)
    updated_by: str | None = None
    updated_at: str | None = None


class AdminUsageOut(BaseModel):
    period: dict[str, str | None]
    users: int
    totals: UsageTotals
    budget: dict[str, float | None]
    by_model: list[UsageModelBreakdown] = Field(default_factory=list)
    by_purpose: list[UsagePurposeBreakdown] = Field(default_factory=list)
    daily: list[UsagePoint] = Field(default_factory=list)
    top_users: list[TopUserUsage] = Field(default_factory=list)
    overrides: list[QuotaOverrideOut] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class QuotaOverrideRequest(BaseModel):
    overrides: dict[str, int | None] = Field(default_factory=dict)
