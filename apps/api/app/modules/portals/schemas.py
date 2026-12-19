from pydantic import BaseModel, Field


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
    mode: str = "existing"
    consent_version: str | None = None
    login_identifier: str | None = None


class ConnectOut(BaseModel):
    connection_id: str
    status: str
    live_view_url: str | None = None
    expires_at: str | None = None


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


class AdapterAdminOut(PortalOut):
    account_count: int = 0
    tos_review_status: str | None = None
    canary: AdapterCanaryOut | None = None
