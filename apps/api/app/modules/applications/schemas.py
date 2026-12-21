from typing import Any

from pydantic import BaseModel

from app.modules.jobs.schemas import JobCardOut


class ApplicationCreateRequest(BaseModel):
    job_id: str
    resume_id: str | None = None
    generation_id: str | None = None
    method: str = "assisted"
    notes: str = ""


class ApplicationUpdateRequest(BaseModel):
    status: str | None = None
    note: str | None = None
    next_action_at: str | None = None
    notes: str | None = None


class ApplicationOut(BaseModel):
    id: str
    job: JobCardOut | None = None
    resume_id: str | None = None
    generation_id: str | None = None
    status: str
    method: str
    applied_at: str | None = None
    killed_at: str | None = None
    notes: str | None = None
    next_action_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class KillRequest(BaseModel):
    """Stop unattended work on an application (always-visible kill switch)."""

    reason: str | None = None


class FollowupRequest(BaseModel):
    next_action_at: str


class FollowupResponse(BaseModel):
    application_id: str
    next_action_at: str
    monthly_applications_submitted: int
    monthly_budget_remaining: float | None = None
    budget_exceeded: bool = False


class EventOut(BaseModel):
    id: int
    type: str
    payload: dict[str, Any] = {}
    created_at: str | None = None
