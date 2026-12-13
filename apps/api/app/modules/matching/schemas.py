from typing import Any

from pydantic import BaseModel

from app.modules.jobs.schemas import JobCardOut


class MatchOut(BaseModel):
    id: str
    score: float
    score_breakdown: dict[str, Any]
    job: JobCardOut
    missing_skills: list[str] = []
    rationale: dict[str, Any] | None = None
    status: str = "new"
    created_at: str | None = None


class MatchPageOut(BaseModel):
    items: list[MatchOut]
    next_cursor: str | None = None
    has_more: bool = False


class MatchRunRequest(BaseModel):
    resume_id: str | None = None


class SkillGapOut(BaseModel):
    skill: str
    count: int


class SkillGapsOut(BaseModel):
    items: list[SkillGapOut]
    matches_considered: int
