from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class JobDTO:
    title: str
    description: str
    apply_url: str
    canonical_url: str
    company_name: str = ""
    location: str = ""
    country: str | None = None
    city: str | None = None
    remote_type: str = "unknown"
    employment_type: str = "unknown"
    seniority: str = "unknown"
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    region: str | None = None
    posted_at: datetime | None = None
    tags: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    external_id: str | None = None
