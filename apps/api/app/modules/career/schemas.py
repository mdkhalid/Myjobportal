from pydantic import BaseModel


class RoadmapStepOut(BaseModel):
    skill: str
    priority: int
    share: float
    why: str
    actions: list[str] = []


class SkillRoadmapOut(BaseModel):
    items: list[RoadmapStepOut]
    matches_considered: int
    total_gap_mentions: int
    generated_by: str
