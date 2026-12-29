"""Salary insights (Phase 5): aggregated ranges with honest provenance.

Aggregates posted salary bounds from active jobs matching simple filters.
Every response carries the sample size, the data window, and the sources —
the UI contract is "sample of postings", never a precise market claim.
Percentiles use nearest-rank over per-job midpoints (min/max bounds when
only one side is posted).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Job, JobSource, JobStatus
from app.modules.career.schemas import (
    SalaryBandOut,
    SalaryInsightsOut,
    SalaryPercentilesOut,
)

MIN_SAMPLE_WARNING = 10


def midpoint(salary_min: float | None, salary_max: float | None) -> float | None:
    if salary_min is None and salary_max is None:
        return None
    if salary_min is None:
        return float(salary_max)  # type: ignore[arg-type]
    if salary_max is None:
        return float(salary_min)
    return (float(salary_min) + float(salary_max)) / 2.0


def percentile(values: Sequence[float], pct: float) -> float | None:
    """Nearest-rank percentile (no interpolation → no false precision)."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100.0 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def summarize_salaries(
    rows: list[dict[str, Any]],
    *,
    currency: str,
    window_days: int,
) -> SalaryInsightsOut:
    """Pure aggregation over [{salary_min, salary_max, source}] rows."""
    values = [
        value
        for row in rows
        if (value := midpoint(row.get("salary_min"), row.get("salary_max"))) is not None
    ]
    sources = sorted(
        {str(row["source"]) for row in rows if row.get("source")}
    )
    band = SalaryBandOut(
        min=min(values) if values else None,
        p25=percentile(values, 25),
        median=percentile(values, 50),
        p75=percentile(values, 75),
        max=max(values) if values else None,
    )
    percentiles = SalaryPercentilesOut(
        p10=percentile(values, 10),
        p25=band.p25,
        p50=band.median,
        p75=band.p75,
        p90=percentile(values, 90),
    )
    warnings: list[str] = []
    if len(values) < MIN_SAMPLE_WARNING:
        warnings.append(
            f"Small sample (n={len(values)}): treat ranges as directional only."
        )
    return SalaryInsightsOut(
        currency=currency.upper(),
        sample_size=len(values),
        window_days=window_days,
        sources=sources,
        band=band,
        percentiles=percentiles,
        warnings=warnings,
    )


async def get_salary_insights(
    db: AsyncSession,
    *,
    currency: str = "USD",
    title_contains: str | None = None,
    region: str | None = None,
    window_days: int = 180,
) -> SalaryInsightsOut:
    """Aggregate posted midpoints for active jobs in the currency/window."""
    from datetime import datetime, timedelta, timezone

    since = datetime.now(timezone.utc) - timedelta(days=max(1, window_days))
    stmt = (
        select(Job.salary_min, Job.salary_max, JobSource.name.label("source"))
        .outerjoin(JobSource, Job.source_id == JobSource.id)
        .where(
            Job.status == JobStatus.active,
            Job.salary_currency == currency.upper(),
            Job.posted_at >= since,
        )
        .where((Job.salary_min.is_not(None)) | (Job.salary_max.is_not(None)))
    )
    if title_contains:
        stmt = stmt.where(func.lower(Job.title).like(f"%{title_contains.strip().lower()}%"))
    if region and region != "both":
        stmt = stmt.where(Job.region == region)
    rows = [
        {"salary_min": r.salary_min, "salary_max": r.salary_max, "source": r.source}
        for r in (await db.execute(stmt)).all()
    ]
    return summarize_salaries(rows, currency=currency, window_days=window_days)
