"""Retention and archive management commands.

Purge commands delete active rows beyond their TTL. Archive commands first
copy the minimal viable fields into ``archive.*`` (F-PHASE3-07) and only
delete live rows when ``--delete`` is supplied. ``purge_archive`` removes
archived rows once their compliance retention window has expired.

Usage:
    python -m app.modules.retention.management purge_matches --ttl-months 12
    python -m app.modules.retention.management archive_matches --cutoff-days 365 --delete
    python -m app.modules.retention.management archive_all --cutoff-days 90
    python -m app.modules.retention.management purge_archive
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BatchItem, Generation, Match, TaskRun
from app.modules.retention.archive import archive_all, archive_table, purge_archive

PURGE_COMMANDS: dict[str, tuple[Any, int]] = {
    "purge_matches": (Match, 12),
    "purge_generations": (Generation, 6),
    "purge_task_runs": (TaskRun, 3),
    "purge_batch_items": (BatchItem, 3),
}

ARCHIVE_COMMANDS: dict[str, tuple[str, int]] = {
    "archive_matches": ("matches", 360),
    "archive_generations": ("generations", 180),
    "archive_task_runs": ("task_runs", 90),
    "archive_batch_items": ("batch_items", 90),
}

ARCHIVE_ALL_CUTOFF_DAYS = 90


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
    assert isinstance(result, CursorResult)
    return {
        "table": table_name,
        "deleted": result.rowcount or 0,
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


_PURGE_FNS = {
    "purge_matches": purge_matches,
    "purge_generations": purge_generations,
    "purge_task_runs": purge_task_runs,
    "purge_batch_items": purge_batch_items,
}


async def _purge_for_name(db: AsyncSession, name: str, ttl_months: int) -> dict[str, object]:
    return await _PURGE_FNS[name](db, ttl_months=ttl_months)


async def purge_all(db: AsyncSession) -> dict[str, object]:
    """Purge every retention-managed table using its default TTL."""
    return {
        name: await _purge_for_name(db, name, default_ttl)
        for name, (_model, default_ttl) in PURGE_COMMANDS.items()
    }


def _add_archive_args(parser: argparse.ArgumentParser, default_days: int) -> None:
    parser.add_argument(
        "--cutoff-days",
        type=int,
        default=default_days,
        help=f"Archive rows older than this many days (default: {default_days})",
    )
    parser.add_argument(
        "--retention-days",
        type=int,
        default=None,
        help="Archive retention window (default: archive_retention_days)",
    )
    parser.add_argument(
        "--delete",
        action="store_true",
        help="Delete live rows after their archive copy is confirmed",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Retention and archive job management commands",
        fromfile_prefix_chars="@",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    for name, (_model, default_ttl) in PURGE_COMMANDS.items():
        subparser = subparsers.add_parser(name, help=f"Purge old {name.removeprefix('purge_')}")
        subparser.add_argument(
            "--ttl-months",
            type=int,
            default=default_ttl,
            help=f"TTL in months (default: {default_ttl})",
        )

    purge_all_parser = subparsers.add_parser("purge_all", help="Purge all tables with default TTLs")
    purge_all_parser.set_defaults()

    for name, (_table, default_days) in ARCHIVE_COMMANDS.items():
        subparser = subparsers.add_parser(name, help=f"Archive old {name.removeprefix('archive_')}")
        _add_archive_args(subparser, default_days)

    archive_all_parser = subparsers.add_parser(
        "archive_all", help="Archive all tables with a shared cutoff"
    )
    _add_archive_args(archive_all_parser, ARCHIVE_ALL_CUTOFF_DAYS)

    subparsers.add_parser(
        "purge_archive", help="Delete archived rows past their retention deadline"
    )
    return parser


async def _run_command(args: argparse.Namespace) -> object:
    from app.db.session import async_session_factory

    async with async_session_factory() as db:
        if args.command in _PURGE_FNS:
            return await _purge_for_name(db, args.command, args.ttl_months)
        if args.command == "purge_all":
            return await purge_all(db)
        if args.command == "archive_all":
            return await archive_all(
                db,
                cutoff_days=args.cutoff_days,
                delete_live=args.delete,
                retention_days=args.retention_days,
            )
        if args.command in ARCHIVE_COMMANDS:
            table_name = ARCHIVE_COMMANDS[args.command][0]
            return await archive_table(
                db,
                table_name,
                cutoff_days=args.cutoff_days,
                delete_live=args.delete,
                retention_days=args.retention_days,
            )
        if args.command == "purge_archive":
            return await purge_archive(db)
        raise ValueError(f"unknown command: {args.command}")


def _main() -> None:
    args = _build_parser().parse_args()
    result = asyncio.run(_run_command(args))
    print(f"Retention: {result}")


if __name__ == "__main__":
    _main()
