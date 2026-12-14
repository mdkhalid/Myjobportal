from typing import Any

from pydantic import BaseModel, Field


class SavedSearchCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    filters: dict[str, Any] = Field(default_factory=dict)
    min_score: float = Field(default=70, ge=0, le=100)
    alerts_enabled: bool = True


class SavedSearchPatchRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    filters: dict[str, Any] | None = None
    min_score: float | None = Field(default=None, ge=0, le=100)
    alerts_enabled: bool | None = None


class SavedSearchOut(BaseModel):
    id: str
    name: str
    filters: dict[str, Any] = {}
    min_score: float
    alerts_enabled: bool
    last_run_at: str | None = None
    created_at: str | None = None


class SavedSearchListOut(BaseModel):
    items: list[SavedSearchOut]


class EvaluateOut(BaseModel):
    saved_search_id: str
    candidates: int
    alerted: int
    job_ids: list[str] = []
    last_run_at: str | None = None


class EvaluateAllOut(BaseModel):
    searches_evaluated: int
    candidates: int
    alerted: int
