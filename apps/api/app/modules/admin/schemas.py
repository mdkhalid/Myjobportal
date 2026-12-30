from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AdminUserOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    status: str
    email_verified: bool
    created_at: str | None = None
    last_login_at: str | None = None
    resume_count: int = 0
    match_count: int = 0
    application_count: int = 0
    generation_count: int = 0


class AdminUserPatchRequest(BaseModel):
    status: str | None = None
    email_verified: bool | None = None


class AuditLogOut(BaseModel):
    id: int
    actor_id: str | None = None
    action: str
    entity: str
    entity_id: str | None = None
    metadata: dict[str, Any] = {}
    ip: str | None = None
    created_at: str | None = None


class AdminConsentOut(BaseModel):
    id: str
    user_id: str
    user_email: str | None = None
    scope: str
    adapter_id: str | None = None
    granted: bool
    version: str
    created_at: str | None = None


class AdminAgentRunOut(BaseModel):
    id: str
    user_id: str | None = None
    user_email: str | None = None
    kind: str
    status: str
    model: str | None = None
    steps: int
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None
    error: str | None = None
    created_at: str | None = None
    finished_at: str | None = None


class AdminAgentStepOut(BaseModel):
    idx: int
    tool: str
    input_hash: str | None = None
    output_hash: str | None = None
    evidence_ok: bool | None = None
    latency_ms: int | None = None


class AdminAgentRunDetailOut(AdminAgentRunOut):
    step_records: list[AdminAgentStepOut] = []


class AdminBatchOut(BaseModel):
    id: str
    user_id: str
    user_email: str | None = None
    status: str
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


class AdminBatchItemOut(BaseModel):
    id: str
    job_id: str
    stage: str
    message: str | None = None
    attempts: int
    error: str | None = None
    generation_id: str | None = None
    application_id: str | None = None
    position: int
    finished_at: str | None = None


class AdminBatchDetailOut(AdminBatchOut):
    items: list[AdminBatchItemOut] = []


class BreakGlassCreateRequest(BaseModel):
    user_id: str
    reason: str = Field(min_length=1, max_length=500)
    ttl_minutes: int | None = Field(default=None, ge=1, le=1440)


class BreakGlassGrantOut(BaseModel):
    id: str
    admin_id: str
    user_id: str
    user_email: str | None = None
    reason: str
    created_at: str | None = None
    expires_at: str | None = None
    revoked_at: str | None = None
    active: bool


class BreakGlassMemoryOut(BaseModel):
    exported_at: str
    facts: list[dict[str, Any]] = []
    answers: list[dict[str, Any]] = []
    preferences: dict[str, Any] = {}
    events: list[dict[str, Any]] = []


class AdminSourceOut(BaseModel):
    id: str
    name: str
    type: str
    enabled: bool
    config: dict[str, Any] = {}
    health: str = "never_synced"
    last_synced_at: str | None = None
    last_error: str | None = None
    job_count: int = 0
    active_job_count: int = 0
    expired_job_count: int = 0
    archived_job_count: int = 0
    jobs_last_24h: int = 0
    jobs_last_7d: int = 0
    created_at: str | None = None


class AdminSourceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: str = Field(default="api", max_length=32)
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)


class AdminSourcePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    type: str | None = Field(default=None, max_length=32)
    enabled: bool | None = None
    config: dict[str, Any] | None = None


class AdminFeedbackAggregateOut(BaseModel):
    action: str
    count: int


class AdminFeedbackTopCompanyOut(BaseModel):
    company: str
    count: int


class AdminFeedbackSummaryOut(BaseModel):
    totals: list[AdminFeedbackAggregateOut] = []
    top_saved_companies: list[AdminFeedbackTopCompanyOut] = []
    top_dismissed_companies: list[AdminFeedbackTopCompanyOut] = []
    top_applied_companies: list[AdminFeedbackTopCompanyOut] = []
    recent_signals: list[dict[str, Any]] = []


class AdminGlobalPreferenceRowOut(BaseModel):
    dimension: str
    key: str
    adjustment: float
    user_count: int
    signal_count: int


class AdminGlobalPreferencesOut(BaseModel):
    items: list[AdminGlobalPreferenceRowOut] = []
    min_users: int
    enabled: bool


class AdminFlagOut(BaseModel):
    key: str
    environment: str
    enabled: bool
    source: str
    default_enabled: bool
    description: str
    updated_by: str | None = None
    updated_at: str | None = None


class FeatureFlagPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    environment: str | None = None
