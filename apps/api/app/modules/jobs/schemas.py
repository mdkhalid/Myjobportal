from typing import Any

from pydantic import BaseModel


class CompanyOut(BaseModel):
    id: str | None = None
    name: str = ""
    logo_url: str | None = None


class JobCardOut(BaseModel):
    id: str
    title: str
    company: CompanyOut
    location: str | None = None
    country: str | None = None
    region: str | None = None
    remote_type: str = "unknown"
    employment_type: str = "unknown"
    seniority: str = "unknown"
    salary: dict[str, Any] | None = None
    posted_at: str | None = None
    tags: list[str] = []
    is_saved: bool = False


class JobDetailOut(JobCardOut):
    description: str = ""
    description_html: str | None = None
    apply_url: str = ""
    source: str | None = None
    first_seen_at: str | None = None


class JobPageOut(BaseModel):
    items: list[JobCardOut]
    next_cursor: str | None = None
    has_more: bool = False
