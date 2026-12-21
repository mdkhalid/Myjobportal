from typing import Any

from pydantic import BaseModel, Field

from app.modules.usage.schemas import QuotaMetric


class BatchSelection(BaseModel):
    mode: str = "selected"
    job_ids: list[str] = Field(default_factory=list)
    min_score: float | None = None


class BatchOptions(BaseModel):
    style: str = "classic"
    cover_letter: bool = False
    limit: int | None = None
    max_cost_usd: float | None = None
    auto_create_accounts: bool = False
    scheduled: bool = False
    consent_required: bool = False
    budget_ceiling: float | None = None
    scheduled: bool = False
    consent_required: bool = False
    budget_ceiling: float | None = None


class BatchCreateRequest(BaseModel):
    resume_id: str | None = None
    selection: BatchSelection = Field(default_factory=BatchSelection)
    options: BatchOptions = Field(default_factory=BatchOptions)


class ExclusionOut(BaseModel):
    job_id: str
    reason: str


class PreflightQuotaOut(BaseModel):
    quotas: dict[str, QuotaMetric] = Field(default_factory=dict)
    accepted: int = 0
    sufficient: bool = True
    shortfalls: dict[str, int] = Field(default_factory=dict)


class PreflightOut(BaseModel):
    accepted: list[str]
    exclusions: list[ExclusionOut]
    total_requested: int
    estimated_cost_usd: float
    portals: list[str] = Field(default_factory=list)
    consents_required: list[str] = Field(default_factory=list)
    quota: PreflightQuotaOut | None = None


class BatchItemOut(BaseModel):
    id: str
    job_id: str
    stage: str
    message: str | None = None
    attempts: int
    error: str | None = None
    resume_id: str | None = None
    generation_id: str | None = None
    application_id: str | None = None
    position: int
    started_at: str | None = None
    finished_at: str | None = None


class BatchOut(BaseModel):
    id: str
    status: str
    selection: dict[str, Any] = {}
    options: dict[str, Any] = {}
    total: int
    queued: int
    running: int
    succeeded: int
    failed: int
    skipped: int
    awaiting_user: int
    estimated_cost_usd: float | None = None
    created_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None


class BatchDetailOut(BatchOut):
    items: list[BatchItemOut] = []
    preflight: PreflightOut | None = None
