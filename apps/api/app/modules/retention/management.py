"""Retention jobs for purging old data beyond configurable TTL (F-PHASE3-03).

This module provides management commands for scheduled cleanup of active
rows (matches, generations, task_runs, batch_items) beyond their TTL. Older
data is archived first by the F-PHASE3-07 archive commands; see
``app.modules.retention.archive``.

Usage (via subprocess or cron):
    python -m app.modules.retention.management purge_matches --ttl-months 12
    python -m app.modules.retention.management purge_generations --ttl-months 6
    python -m app.modules.retention.management purge_task_runs --ttl-months 3
    python -m app.modules.retention.management purge_batch_items --ttl-months 3
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BatchItem, Generation, Match, TaskRun

ARG_PARSER = argparse.ArgumentParser(
    description="Retention job management commands",
    fromfile_prefix_chars="@",
)

COMMANDS: dict[str, tuple[Any, int]] = {
    "purge_matches": (Match, 12),
    "purge_generations": (Generation, 6),
    "purge_task_runs": (TaskRun, 3),
    "purge_batch_items": (BatchItem, 3),
}


def _get_ttl_date(ttl_months: int | None) -> datetime | None:
    """Compute the cutoff date based on TTL in months."""
    if ttl_months is None:
        return None
    return datetime.now(timezone.utc) - timedelta(days=ttl_months * 30)


async def _purge_table(
    db: AsyncSession,
    table_model: Any,
    ttl_months: int | None,
    table_name: str,
) -> dict[str, object]:
    """Delete rows older than TTL from a given table."""
    cutoff = _get_ttl_date(ttl_months)
    if cutoff is None:
        return {"table": table_name, "deleted": 0, "skipped": "no ttl specified"}

    result = await db.execute(delete(table_model).where(table_model.created_at < cutoff))
    await db.commit()
    return {
        "table": table_name,
        "deleted": result.rowcount,
        "cutoff_at": cutoff.isoformat(),
        "ttl_months": ttl_months,
    }


async def purge_matches(db: AsyncSession, ttl_months: int | None = None) -> dict[str, object]:
    """Purge old matches beyond TTL."""
    return await _purge_table(db, Match, ttl_months, "matches")


async def purge_generations(db: AsyncSession, ttl_months: int | None = None) -> dict[str, object]:
    """Purge old generations beyond TTL."""
    return await _purge_table(db, Generation, ttl_months, "generations")


async def purge_task_runs(db: AsyncSession, ttl_months: int | None = None) -> dict[str, object]:
    """Purge old task runs beyond TTL."""
    return await _purge_table(db, TaskRun, ttl_months, "task_runs")


async def purge_batch_items(db: AsyncSession, ttl_months: int | None = None) -> dict[str, object]:
    """Purge old batch items beyond TTL."""
    return await _purge_table(db, BatchItem, ttl_months, "batch_items")


async def purge_all(db: AsyncSession) -> dict[str, object]:
    """Purge every retention-managed table using its default TTL."""
    return {
        name: await _purge_for_name(db, name, default_ttl)
        for name, (_model, default_ttl) in COMMANDS.items()
    }


async def _purge_for_name(db: AsyncSession, name: str, ttl_months: int) -> dict[str, object]:
    purge_fn = {
        "purge_matches": purge_matches,
        "purge_generations": purge_generations,
        "purge_task_runs": purge_task_runs,
        "purge_batch_items": purge_batch_items,
    }[name]
    return await purge_fn(db, ttl_months=ttl_months)


def _main() -> None:
    subparsers = ARG_PARSER.add_subparsers(dest="command", required=True)
    for name, (_model, default_ttl) in COMMANDS.items():
        subparser = subparsers.add_parser(name, help=f"Purge old {name.removeprefix('purge_')}")
        subparser.add_argument(
            "--ttl-months",
            type=int,
            default=default_ttl,
            help=f"TTL in months (default: {default_ttl})",
        )

    args = ARG_PARSER.parse_args()

    async def _run() -> None:
        from app.db.session import async_session_factory

        async with async_session_factory() as db:
            result = await _purge_for_name(db, args.command, args.ttl_months)
            print(f"Retention: {result}")

    asyncio.run(_run())


if __name__ == "__main__":
    _main()
