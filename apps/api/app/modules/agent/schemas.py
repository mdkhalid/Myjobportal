from typing import Any

from pydantic import BaseModel, Field


class AgentRunCreateRequest(BaseModel):
    resume_id: str | None = None
    limit: int = Field(default=40, ge=1, le=40)


class AgentStepOut(BaseModel):
    idx: int
    tool: str
    input_hash: str | None = None
    output_hash: str | None = None
    evidence_ok: bool | None = None
    latency_ms: int | None = None


class AgentRunOut(BaseModel):
    id: str
    kind: str
    status: str
    input: dict[str, Any] = {}
    output: dict[str, Any] | None = None
    model: str | None = None
    steps: int
    error: str | None = None
    created_at: str | None = None
    finished_at: str | None = None


class AgentRunDetailOut(AgentRunOut):
    step_records: list[AgentStepOut] = []


class ApplyAttemptCreateRequest(BaseModel):
    batch_id: str
    item_id: str
    dry_run: bool = True


class ApplyAttemptOut(BaseModel):
    id: str
    job_id: str
    batch_item_id: str | None = None
    adapter_id: str | None = None
    resume_version: int
    stage: str
    dry_run: bool = True
    evidence: dict[str, Any] = {}
    error: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class LiveViewCreateOut(BaseModel):
    attempt_id: str
    session_id: str
    status: str
    expires_at: str | None = None
    frame_url: str


class LiveViewInputRequest(BaseModel):
    action: str
    field: str | None = None
    value: str | None = None
    url: str | None = None


class LiveViewInputOut(BaseModel):
    action: str
    ok: bool
    final_url: str | None = None
    blocker: str | None = None


class HandoffRequest(BaseModel):
    answers: dict[str, Any] = Field(default_factory=dict)
    consent_to_reuse_answers: bool = False


class ClarificationOut(BaseModel):
    id: str
    kind: str
    fact_key: str
    question: str
    context: dict[str, Any] = {}
    status: str
    answer: Any | None = None
    answered_at: str | None = None
    run_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class ClarificationAnswerRequest(BaseModel):
    answer: Any
