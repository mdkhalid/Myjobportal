from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import (
    Company,
    EmploymentType,
    Job,
    JobSource,
    JobStatus,
    RemoteType,
    Seniority,
)
from app.modules.feature_flags.service import get_environment_flag
from app.modules.ingestion.base import JobSourceAdapter
from app.modules.ingestion.dto import JobDTO
from app.modules.ingestion.registry import get_adapter

REGION_BY_COUNTRY = {
    "IN": "india",
}


def _content_hash(dto: JobDTO) -> str:
    raw = "|".join(
        [
            dto.title.strip().lower(),
            dto.company_name.strip().lower(),
            (dto.location or "").strip().lower(),
            re.sub(r"\s+", " ", dto.description.strip().lower())[:2000],
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _infer_region(dto: JobDTO) -> str:
    if dto.region:
        return dto.region
    if dto.country and dto.country.upper() == "IN":
        return "india"
    if dto.country:
        return "international"
    if "india" in (dto.location or "").lower():
        return "india"
    if dto.remote_type == "remote":
        return "remote_global"
    return "international"


async def _get_or_create_source(db: AsyncSession, name: str, source_type: str) -> JobSource:
    source = await db.scalar(select(JobSource).where(JobSource.name == name))
    if source is None:
        source = JobSource(name=name, type=source_type, config={}, enabled=True)
        db.add(source)
        await db.flush()
    return source


async def _get_or_create_company(db: AsyncSession, name: str) -> Company | None:
    cleaned = name.strip()
    if not cleaned:
        return None
    company = await db.scalar(select(Company).where(Company.name == cleaned))
    if company is None:
        company = Company(name=cleaned)
        db.add(company)
        await db.flush()
    return company


def _enum_or_default(
    enum_cls: type[RemoteType] | type[EmploymentType] | type[Seniority], value: str
) -> RemoteType | EmploymentType | Seniority:
    try:
        return enum_cls(value)
    except ValueError:
        return enum_cls.unknown


async def upsert_jobs(db: AsyncSession, source_name: str, dtos: list[JobDTO]) -> dict[str, int]:
    source = await _get_or_create_source(db, source_name, "api")
    created = 0
    updated = 0
    skipped = 0

    for dto in dtos:
        if not dto.title.strip() or not dto.canonical_url.strip():
            skipped += 1
            continue
        content_hash = _content_hash(dto)
        existing = await db.scalar(
            select(Job).where(
                (Job.canonical_url == dto.canonical_url) | (Job.content_hash == content_hash)
            )
        )
        company = await _get_or_create_company(db, dto.company_name)
        now = datetime.now(timezone.utc)
        if existing is None:
            job = Job(
                source_id=source.id,
                external_id=dto.external_id,
                company_id=company.id if company else None,
                title=dto.title.strip(),
                description=dto.description.strip(),
                location=dto.location or None,
                country=dto.country,
                city=dto.city,
                remote_type=_enum_or_default(RemoteType, dto.remote_type),
                employment_type=_enum_or_default(EmploymentType, dto.employment_type),
                seniority=_enum_or_default(Seniority, dto.seniority),
                salary_min=dto.salary_min,
                salary_max=dto.salary_max,
                salary_currency=dto.salary_currency,
                salary_period=dto.salary_period,
                region=_infer_region(dto),
                posted_at=dto.posted_at,
                apply_url=dto.apply_url,
                canonical_url=dto.canonical_url,
                content_hash=content_hash,
                tags=dto.tags,
                skills=dto.skills,
                status=JobStatus.active,
                first_seen_at=now,
                last_seen_at=now,
            )
            db.add(job)
            created += 1
        else:
            existing.last_seen_at = now
            existing.status = JobStatus.active
            if dto.description.strip():
                existing.description = dto.description.strip()
            updated += 1
        await db.flush()

    source.last_synced_at = datetime.now(timezone.utc)
    source.last_error = None
    await db.commit()
    return {"created": created, "updated": updated, "skipped": skipped}


async def ingest_source(
    db: AsyncSession, source_name: str, adapter: JobSourceAdapter | None = None
) -> dict[str, int]:
    adapter = adapter or get_adapter(source_name)
    if adapter.requires_new_sources_flag and not await get_environment_flag(
        db, "new_sources"
    ):
        raise ApiError(
            409,
            "NEW_SOURCES_DISABLED",
            "New job sources are disabled by feature flag.",
        )
    dtos: list[JobDTO] = []
    async for dto in adapter.fetch():
        dtos.append(dto)
    return await upsert_jobs(db, source_name, dtos)
