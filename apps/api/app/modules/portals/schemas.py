from pydantic import BaseModel, ConfigDict, Field


class PortalAccountSummaryOut(BaseModel):
    status: str
    last_used_at: str | None = None


class PortalOut(BaseModel):
    id: str
    domain: str
    name: str
    version: str
    status: str
    capabilities: list[str] = []
    account: PortalAccountSummaryOut
    consent_required: bool = True
    account_creation_enabled: bool = False
    account_creation_consent: bool = False


class PortalAccountOut(BaseModel):
    id: str
    adapter_id: str
    domain: str
    status: str
    login_identifier: str | None = None
    has_credentials: bool = False
    session_expires_at: str | None = None
    last_used_at: str | None = None
    consented_at: str | None = None


class ConnectRequest(BaseModel):
    # Credentials (passwords, OTP codes, CAPTCHA tokens) are never accepted
    # by this API; unknown fields are rejected rather than silently ignored.
    model_config = ConfigDict(extra="forbid")

    mode: str = "existing"
    consent_version: str | None = None
    account_creation_consent_version: str | None = None
    login_identifier: str | None = None


class ConnectOut(BaseModel):
    connection_id: str
    status: str
    live_view_url: str | None = None
    expires_at: str | None = None
    verification_required: bool = False
    handoff_reason: str | None = None


class ConsentCreateRequest(BaseModel):
    scope: str
    adapter_id: str | None = None
    version: str = Field(min_length=1, max_length=100)
    granted: bool = True


class ConsentOut(BaseModel):
    id: str
    scope: str
    adapter_id: str | None = None
    granted: bool
    version: str
    created_at: str | None = None


class AdapterAdminPatchRequest(BaseModel):
    status: str


class AdapterCanaryCheckOut(BaseModel):
    name: str
    ok: bool
    detail: str


class AdapterCanaryOut(BaseModel):
    status: str
    ran_at: str | None = None
    fixture_version: str | None = None
    adapter_version: str | None = None
    failure_reasons: list[str] = []
    checks: list[AdapterCanaryCheckOut] = []


class AdapterMetricsOut(BaseModel):
    """Real-run quality metrics for an adapter over a bounded window."""

    window_days: int = 30
    attempts: int = 0
    submitted: int = 0
    failed: int = 0
    handoffs: int = 0
    success_rate: float = 0.0
    handoff_rate: float = 0.0
    avg_latency_ms: float | None = None


class AdapterAdminOut(PortalOut):
    account_count: int = 0
    tos_review_status: str | None = None
    canary: AdapterCanaryOut | None = None
    metrics: AdapterMetricsOut = Field(default_factory=AdapterMetricsOut)
