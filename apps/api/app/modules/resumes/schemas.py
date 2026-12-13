from typing import Any

from pydantic import BaseModel


class ResumeOut(BaseModel):
    id: str
    kind: str
    title: str | None = None
    parse_status: str
    parsed: dict[str, Any] | None = None
    confidence: dict[str, Any] | None = None
    version: int = 1
    created_at: str | None = None


class ResumePatch(BaseModel):
    parsed: dict[str, Any]
