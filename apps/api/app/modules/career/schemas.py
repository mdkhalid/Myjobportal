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


class SalaryBandOut(BaseModel):
    min: float | None = None
    p25: float | None = None
    median: float | None = None
    p75: float | None = None
    max: float | None = None


class SalaryPercentilesOut(BaseModel):
    p10: float | None = None
    p25: float | None = None
    p50: float | None = None
    p75: float | None = None
    p90: float | None = None


class SalaryInsightsOut(BaseModel):
    currency: str
    sample_size: int
    window_days: int
    sources: list[str] = []
    band: SalaryBandOut
    percentiles: SalaryPercentilesOut
    warnings: list[str] = []


class StarScaffoldOut(BaseModel):
    situation: str
    task: str
    action: str
    result: str
    fact_ids: list[str] = []


class InterviewQuestionOut(BaseModel):
    kind: str
    skill: str | None = None
    question: str
    why: str
    star: StarScaffoldOut | None = None


class InterviewPrepOut(BaseModel):
    job_id: str
    job_title: str
    questions: list[InterviewQuestionOut]
    generated_by: str


class DayActionOut(BaseModel):
    day: int
    kind: str
    title: str


class CareerPlanOut(BaseModel):
    summary: str
    days: list[DayActionOut]
    generated_by: str
