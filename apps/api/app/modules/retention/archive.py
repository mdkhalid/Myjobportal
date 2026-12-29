"""Archive-first data lifecycle for retention-managed tables (F-PHASE3-07).

Old rows are copied into ``archive.*`` with a small, stable subset of fields
before they are removed from the live table. The copy is idempotent, RLS is
enabled on every archived user table, and each run is recorded in
``archive.operations`` so an operator can prove what was moved and when.

Deletion from the live table is opt-in (``delete_live=True``/``--delete``);
the default is a safe copy-only pass. A separate ``purge_archive`` command
removes archived rows once their ``retain_until`` deadline has passed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import TextClause, text
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings


@dataclass(frozen=True)
class ArchiveTable:
    """Column mapping from a live table to its minimal archived shape."""

    name: str
    columns: tuple[str, ...]
    select: tuple[str, ...]


ARCHIVE_TABLES: dict[str, ArchiveTable] = {
    "matches": ArchiveTable(
        name="matches",
        columns=(
            "id",
            "user_id",
            "job_id",
            "resume_id",
            "score",
            "status",
            "rationale",
            "missing_skills",
            "model_version",
            "created_at",
        ),
        select=(
            "id",
            "user_id",
            "job_id",
            "resume_id",
            "score",
            "status::text",
            "rationale::jsonb",
            "missing_skills::jsonb",
            "model_version",
            "created_at",
        ),
    ),
    "generations": ArchiveTable(
        name="generations",
        columns=(
            "id",
            "user_id",
            "job_id",
            "type",
            "status",
            "prompt_version",
            "model",
            "provider",
            "tokens_in",
            "tokens_out",
            "cost_usd",
            "error",
            "created_at",
            "completed_at",
        ),
        select=(
            "id",
            "user_id",
            "job_id",
            "type::text",
            "status::text",
            "prompt_version",
            "model",
            "provider",
            "tokens_in",
            "tokens_out",
            "cost_usd",
            "error",
            "created_at",
            "completed_at",
        ),
    ),
    "task_runs": ArchiveTable(
        name="task_runs",
        columns=(
            "id",
            "task_name",
            "queue",
            "status",
            "error",
            "user_id",
            "correlation_id",
            "started_at",
            "finished_at",
            "created_at",
        ),
        select=(
            "id",
            "task_name",
            "queue",
            "status::text",
            "error",
            "user_id",
            "correlation_id",
            "started_at",
            "finished_at",
            "created_at",
        ),
    ),
    "batch_items": ArchiveTable(
        name="batch_items",
        columns=(
            "id",
            "batch_id",
            "user_id",
            "job_id",
            "generation_id",
            "application_id",
            "stage",
            "message",
            "attempts",
            "error",
            "position",
            "started_at",
            "finished_at",
            "created_at",
        ),
        select=(
            "id",
            "batch_id",
            "user_id",
            "job_id",
            "generation_id",
            "application_id",
            "stage::text",
            "message",
            "attempts",
            "error",
            "position",
            "started_at",
            "finished_at",
            "created_at",
        ),
    ),
}


def _insert_sql(table: ArchiveTable) -> TextClause:
    columns = ", ".join((*table.columns, "archived_at", "retain_until"))
    values = ", ".join((*table.select, "now()", ":retain_until"))
    return text(
        f"INSERT INTO archive.{table.name} ({columns}) "
        f"SELECT {values} FROM {table.name} AS live "
        "WHERE live.created_at < :cutoff "
        "ON CONFLICT (id) DO NOTHING"
    )


def _delete_sql(table: ArchiveTable) -> TextClause:
    return text(
        f"DELETE FROM {table.name} AS live "
        "WHERE live.created_at < :cutoff "
        f"AND EXISTS (SELECT 1 FROM archive.{table.name} a WHERE a.id = live.id)"
    )


def _retention_deadline(retention_days: int) -> datetime:
    if retention_days <= 0:
        return datetime(9999, 12, 31, tzinfo=timezone.utc)
    return datetime.now(timezone.utc) + timedelta(days=retention_days)


async def archive_table(
    db: AsyncSession,
    table_name: str,
    *,
    cutoff_days: int,
    delete_live: bool = False,
    retention_days: int | None = None,
) -> dict[str, object]:
    """Copy rows older than ``cutoff_days`` into the archive schema.

    ``delete_live`` removes a live row only after a matching archived key is
    present, so a failed copy can never leave the source row deleted.
    """
    if cutoff_days <= 0:
        raise ValueError("cutoff_days must be positive")
    try:
        table = ARCHIVE_TABLES[table_name]
    except KeyError as exc:
        raise ValueError(f"unknown archive table: {table_name}") from exc

    settings = get_settings()
    retention = settings.archive_retention_days if retention_days is None else retention_days
    cutoff = datetime.now(timezone.utc) - timedelta(days=cutoff_days)
    retain_until = _retention_deadline(retention)

    operation = await db.execute(
        text(
            "INSERT INTO archive.operations "
            "(table_name, archived_before, delete_live, details) "
            "VALUES (:table_name, :cutoff, :delete_live, :details) "
            "RETURNING operation_id"
        ),
        {
            "table_name": table_name,
            "cutoff": cutoff,
            "delete_live": delete_live,
            "details": json.dumps({"retention_days": retention, "cutoff_days": cutoff_days}),
        },
    )
    operation_id = operation.scalar_one()

    try:
        inserted = await db.execute(
            _insert_sql(table), {"cutoff": cutoff, "retain_until": retain_until}
        )
        assert isinstance(inserted, CursorResult)
        deleted = 0
        if delete_live:
            removed = await db.execute(_delete_sql(table), {"cutoff": cutoff})
            assert isinstance(removed, CursorResult)
            deleted = removed.rowcount or 0

        await db.execute(
            text(
                "UPDATE archive.operations "
                "SET row_count = :row_count, deleted_count = :deleted_count, "
                "finished_at = now(), status = 'completed' "
                "WHERE operation_id = :operation_id"
            ),
            {
                "row_count": inserted.rowcount,
                "deleted_count": deleted,
                "operation_id": operation_id,
            },
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return {
        "table": table_name,
        "operation_id": str(operation_id),
        "cutoff_at": cutoff.isoformat(),
        "retain_until": retain_until.isoformat(),
        "archived": inserted.rowcount,
        "deleted": deleted,
    }


async def archive_all(
    db: AsyncSession,
    *,
    cutoff_days: int,
    delete_live: bool = False,
    retention_days: int | None = None,
) -> dict[str, object]:
    """Archive every managed table with the same cutoff and retention."""
    return {
        name: await archive_table(
            db,
            name,
            cutoff_days=cutoff_days,
            delete_live=delete_live,
            retention_days=retention_days,
        )
        for name in ARCHIVE_TABLES
    }


async def purge_archive(db: AsyncSession) -> dict[str, int]:
    """Delete archived rows whose retention deadline has passed."""
    results: dict[str, int] = {}
    for name in ARCHIVE_TABLES:
        result = await db.execute(text(f"DELETE FROM archive.{name} WHERE retain_until < now()"))
        assert isinstance(result, CursorResult)
        results[name] = result.rowcount or 0
    await db.commit()
    return results
