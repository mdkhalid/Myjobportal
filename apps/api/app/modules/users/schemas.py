from typing import Any

from pydantic import BaseModel

from app.modules.auth.schemas import UserOut


class ProfileOut(BaseModel):
    headline: str | None = None
    summary: str | None = None
    location: str | None = None
    country: str | None = None
    timezone: str | None = None
    years_experience: float | None = None
    desired_titles: list[str] = []
    desired_locations: list[str] = []
    remote_pref: str = "unknown"
    min_salary: int | None = None
    salary_currency: str | None = None
    employment_types: list[str] = []
    skills: list[Any] = []
    links: dict[str, Any] = {}
    excluded_companies: list[str] = []
    preferences: dict[str, Any] = {}


class ProfilePatch(BaseModel):
    headline: str | None = None
    summary: str | None = None
    location: str | None = None
    country: str | None = None
    timezone: str | None = None
    years_experience: float | None = None
    desired_titles: list[str] | None = None
    desired_locations: list[str] | None = None
    remote_pref: str | None = None
    min_salary: int | None = None
    salary_currency: str | None = None
    employment_types: list[str] | None = None
    skills: list[Any] | None = None
    links: dict[str, Any] | None = None
    excluded_companies: list[str] | None = None
    preferences: dict[str, Any] | None = None


class MeOut(UserOut):
    profile: ProfileOut | None = None
