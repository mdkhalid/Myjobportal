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
