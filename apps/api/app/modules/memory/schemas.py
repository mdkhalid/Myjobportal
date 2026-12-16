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


class AnswerCreateRequest(BaseModel):
    question_text: str = Field(min_length=1, max_length=2000)
    answer: Any
    answer_type: str = "text"
    consent_to_reuse: bool = False
    source: str = "application_answer"


class AnswerPatchRequest(BaseModel):
    answer: Any = None
    answer_type: str | None = None
    consent_to_reuse: bool | None = None
    source: str | None = None


class AnswerOut(BaseModel):
    id: str
    question_text: str
    question_key: str
    answer: Any
    answer_type: str
    source: str
    consent_to_reuse: bool
    confirmed_at: str | None = None
    version: int
    last_used_at: str | None = None
    use_count: int
    score: float | None = None
    created_at: str | None = None
    updated_at: str | None = None


class AnswerListOut(BaseModel):
    items: list[AnswerOut]


class ProvenanceOut(BaseModel):
    fact: FactOut | None = None
    answer: AnswerOut | None = None
    history: list[MemoryEventOut]


class PreferenceSignalOut(BaseModel):
    id: str
    job_id: str | None = None
    action: str
    weight: float
    features: dict[str, Any] = {}
    created_at: str | None = None


class PreferencesOut(BaseModel):
    enabled: bool
    weights: dict[str, dict[str, float]] = {}
    signal_count: int = 0
    signals: list[PreferenceSignalOut] = []
    updated_at: str | None = None


class PreferenceToggleRequest(BaseModel):
    enabled: bool


class ExportCreatedOut(BaseModel):
    task_id: str
    status: str


class ExportStatusOut(BaseModel):
    task_id: str
    status: str
    download_url: str | None = None
    expires_at: str | None = None
    counts: dict[str, int] | None = None
    error: str | None = None
    created_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
