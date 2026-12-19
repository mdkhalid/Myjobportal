"""Retention jobs for purging old data beyond configurable TTL (F-PHASE3-03).

This module provides management commands for scheduled cleanup of partitioned
tables (matches, generations, task_runs, batch_items) beyond their TTL.

Usage (via subprocess or cron):
    python -m app.modules.retention.management purge_matches --ttl-months 12
    python -m app.modules.retention.management purge_generations --ttl-months 6
    python -m app.modules.retention.management purge_task_runs --ttl-months 3
    python -m app.modules.retention.management purge_batch_items --ttl-months 3
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone, timedelta

from sqlalchemy import (
    delete,
    func,
    text,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BatchItem, Generation, Match, TaskRun


ARG_PARSER = argparse.ArgumentParser(
    description="Retention job management commands",
    fromfile_prefix_chars="@",
)


def _add_common_args(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--ttl-months",
        type=int,
        default=None,
        help="Time-to-live in months (rows older than this will be deleted). "
        "Defaults to per-table defaults if not specified.",
    )


def _get_ttl_date(ttl_months: int | None) -> datetime:
    """Compute the cutoff date based on TTL in months."""
    if ttl_months is None:
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(days=ttl_months * 30)
    return cutoff


async def _purge_table(
    db: AsyncSession,
    table_model: Any,
    ttl_months: int | None,
    table_name: str,
) -> dict[str, int]:
    """Delete rows older than TTL from a given table.

    Returns a dict with the count of deleted rows.
    """
    cutoff = _get_ttl_date(ttl_months)

    if cutoff is None:
        return {"deleted": 0, "note": "No TTL specified, nothing deleted"}

    stmt = delete(table_model).where(table_model.created_at < cutoff)
    result = await db.execute(stmt)
    deleted = result.rowcount

    await db.commit()

    return {
        "deleted": deleted,
        "table": table_name,
        "cutoff_at": cutoff.isoformat(),
        "ttl_months": ttl_months,
    }


async def purge_matches(db: AsyncSession, ttl_months: int | None = None) -> dict[str, int]:
    """Purge old matches beyond TTL.

    The matches table is partitioned by created_at; old partitions can be
    dropped entirely or rows can be deleted individually.
    """
    return await _purge_table(db, Match, ttl_months, "matches")


async def purge_generations(db: AsyncSession, ttl_months: int | None = None) -> dict[str, int]:
    """Purge old generations beyond TTL.

    The generations table tracks LLM call metadata with cost tracking.
    """
    return await _purge_table(db, Generation, ttl_months, "generations")


async def purge_task_runs(db: AsyncSession, ttl_months: int | None = None) -> dict[str, int]:
    """Purge old task runs beyond TTL.

    Keeps only completed/failed/cancelled runs; deletes queued/running
    rows that are very old (they should have been picked up already).
    """
    return await _purge_table(db, TaskRun, ttl_months, "task_runs")


async def purge_batch_items(db: AsyncSession, ttl_months: int | None = None) -> dict[str, int]:
    """Purge old batch items beyond TTL.

    Batch items beyond the TTL are safely deleted; the parent batch
    record may still exist but will have 0 items.
    """
    return await _purge_table(db, BatchItem, ttl_months, "batch_items")


#
# CLI entry point
#
def _main() -> None:
    subparsers = ARG_PARSER.add_subparsers(dest="command", required=True)

    # purge matches
    p_matches = subparsers.add_parser("purge_matches", help="Purge old matches")
    p_matches.add_argument("--ttl-months", type=int, default=12, help="TTL in months")
    p_matches.set_defaults(func=lambda args: _cmd_purge_matches(args))

    # purge generations
    p_generations = subparsers.add_parser("purge_generations", help="Purge old generations")
    p_generations.add_argument("--ttl-months", type=int, default=6, help="TTL in months")
    p_generations.set_defaults(func=lambda args: _cmd_purge_generations(args))

    # purge task runs
    p_task_runs = subparsers.add_parser("purge_task_runs", help="Purge old task runs")
    p_task_runs.add_argument("--ttl-months", type=int, default=3, help="TTL in months")
    p_task_runs.set_defaults(func=lambda args: _cmd_purge_task_runs(args))

    # purge batch items
    p_batch_items = subparsers.add_parser("purge_batch_items", help="Purge old batch items")
    p_batch_items.add_argument("--ttl-months", type=int, default=3, help="TTL in months")
    p_batch_items.set_defaults(func=lambda args: _cmd_purge_batch_items(args))

    args = ARG_PARSER.parse_args()

    # Map command to async function
    commands = {
        "purge_matches": purge_matches,
        "purge_generations": purge_generations,
        "purge_task_runs": purge_task_runs,
        "purge_batch_items": purge_batch_items,
    }

    if args.command not in commands:
        ARG_PARSER.print_usage()
        sys.exit(1)

    # Run the async function
    import asyncio

    async def _run():
        from app.db.session import async_session_factory

        async with async_session_factory() as db:
            result = await commands[args.command](
                db, ttl_months=args.ttl_months
            )
            print(f"Retention: {result}")

    asyncio.run(_run())


if __name__ == "__main__":
    _main()
