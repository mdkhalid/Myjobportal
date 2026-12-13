from typing import Any

from pydantic import BaseModel, Field


class FactCreateRequest(BaseModel):
    kind: str
    fact_key: str = Field(min_length=1, max_length=300)
    value: Any
    source: str = "user_edit"
    confidence: float | None = Field(default=None, ge=0, le=1)


class FactPatchRequest(BaseModel):
    value: Any = None
    source: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)


class FactOut(BaseModel):
    id: str
    kind: str
    fact_key: str
    value: Any
    source: str
    confidence: float | None = None
    confirmed_at: str | None = None
    version: int
    superseded_by: str | None = None
    last_used_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class FactListOut(BaseModel):
    items: list[FactOut]


class ForgetRequest(BaseModel):
    entity: str
    id: str


class SyncRequest(BaseModel):
    resume_id: str | None = None


class SyncOut(BaseModel):
    resume_id: str
    synced: int
    created: int
    updated: int
    unchanged: int
    conflicts: int


class MemoryEventOut(BaseModel):
    id: int
    type: str
    entity: str
    entity_id: str | None = None
    payload: dict[str, Any] = {}
    created_at: str | None = None


class ProvenanceOut(BaseModel):
    fact: FactOut
    history: list[MemoryEventOut]
