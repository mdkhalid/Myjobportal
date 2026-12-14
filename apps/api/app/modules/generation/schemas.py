from typing import Any

from pydantic import BaseModel


class GenerationCreateRequest(BaseModel):
    job_id: str
    resume_id: str
    type: str = "tailored_resume"
    style: str = "classic"


class GenerationOut(BaseModel):
    id: str
    type: str
    status: str
    job_id: str
    resume_id: str
    result: dict[str, Any] | None = None
    validation: dict[str, Any] | None = None
    pdf_available: bool = False
    style: str = "classic"
    prompt_version: str | None = None
    model: str | None = None
    error: str | None = None
    created_at: str | None = None
    completed_at: str | None = None
