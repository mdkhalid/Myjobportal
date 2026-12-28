from __future__ import annotations

import asyncio
import hashlib
import re
from datetime import datetime, timezone
from typing import Any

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
from app.modules.ingestion.config import CONFIG_LIMITS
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

    # Embeddings (best-effort batch): jobs missing vectors are embedded in
    # one provider call; failures leave NULL and hybrid recall skips them.
    from app.integrations.llm import embeddings_enabled
    from app.integrations.vector.embeddings import embed_texts, job_text

    if embeddings_enabled():
        pending = list(
            (
                await db.scalars(
                    select(Job).where(Job.embedding.is_(None), Job.status == JobStatus.active)
                )
            ).all()
        )
        texts = [job_text(job.title, job.description) for job in pending]
        try:
            vectors = await embed_texts(texts)
            for job, vector in zip(pending, vectors, strict=True):
                job.embedding = vector
            await db.flush()
        except Exception:
            await db.rollback()

    source.last_synced_at = datetime.now(timezone.utc)
    source.last_error = None
    await db.commit()
    return {"created": created, "updated": updated, "skipped": skipped}


def _config_limit(config: dict[str, Any], key: str) -> int:
    """Read a bounded source config value, falling back to its upper limit."""
    low, high = CONFIG_LIMITS[key]
    value = config.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        return high
    return value if low <= value <= high else high


async def _collect_dtos(adapter: JobSourceAdapter, config: dict[str, Any]) -> list[JobDTO]:
    """Apply per-source item caps, throttles and fetch timeouts while reading."""
    max_items = _config_limit(config, "max_items_per_sync")
    timeout_seconds = _config_limit(config, "request_timeout_seconds")
    rate_limit = _config_limit(config, "rate_limit_per_minute")
    interval = 60.0 / rate_limit if rate_limit > 0 else 0.0

    dtos: list[JobDTO] = []
    iterator = adapter.fetch().__aiter__()
    while len(dtos) < max_items:
        try:
            dto = await asyncio.wait_for(iterator.__anext__(), timeout=timeout_seconds)
        except StopAsyncIteration:
            break
        dtos.append(dto)
        if interval and len(dtos) < max_items:
            await asyncio.sleep(interval)
    return dtos


async def ingest_source(
    db: AsyncSession, source_name: str, adapter: JobSourceAdapter | None = None
) -> dict[str, int]:
    adapter = adapter or get_adapter(source_name)
    if adapter.requires_new_sources_flag and not await get_environment_flag(db, "new_sources"):
        raise ApiError(
            409,
            "NEW_SOURCES_DISABLED",
            "New job sources are disabled by feature flag.",
        )
    source = await _get_or_create_source(db, source_name, "api")
    config = source.config if isinstance(source.config, dict) else {}
    dtos = await _collect_dtos(adapter, config)
    return await upsert_jobs(db, source_name, dtos)
