"""Async memory export (F-MEM-04 leftover).

Spec (docs/API.md): ``202 {task_id}`` + a ZIP including facts, answers, and
consents, downloadable when ready. The synchronous JSON download that shipped
first is replaced by this task-based flow:

- ``POST /memory/export`` creates a ``task_runs`` row (``export_memory``) and
  executes it. Execution is inline — the Phase 1/2 pattern used by resume
  parsing and batch generation, since no worker service runs in the default
  Compose stack; the same runner is registered as an ARQ worker function for
  deployments that run one. The ``202`` contract is unchanged either way:
  callers poll ``GET /memory/export/{task_id}``.
- The ZIP is stored in object storage under ``users/{user_id}/exports/`` and
  served only to its owner via ``GET /memory/export/{task_id}/download``
  (authenticated byte stream; the storage backends' ``signed_url`` is a stub
  that returns unsigned/local URLs, so streaming through the API is both
  functional with the local backend and owner-checked on every download).
  Downloads expire after ``memory_export_retention_days`` (default 7);
  object-storage cleanup of expired exports remains a retention follow-up.
- Every attempt records a ``memory_events`` audit row (``export.created`` /
  ``export.failed``) after the snapshot is taken, and publishes a
  ``memory.export_ready`` / ``memory.export_failed`` notification. No schema
  change: task state lives in ``task_runs.payload``.

ZIP layout: ``manifest.json``, ``facts.json``, ``answers.json``,
``consents.json``, ``preferences.json``, ``events.json``, ``README.txt``.
Row caps follow the synchronous export this replaces (facts/answers/events
are capped by ``export_memory``); the manifest counts reflect included rows.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import Consent, MemoryEvent, TaskRun, TaskStatus, User
from app.db.session import set_user_context
from app.integrations.storage import get_storage
from app.modules.memory.service import export_memory
from app.modules.notifications.service import publish_notification

EXPORT_TASK_NAME = "export_memory"
EXPORT_QUEUE = "default"
EXPORT_FORMAT = "myjobportal-memory-export"
EXPORT_FORMAT_VERSION = 1
EXPORT_FILE_NAME = "memory-export.zip"

_README = """\
MyJobPortal memory export
=========================

manifest.json    Format, exported-at timestamp, and included-row counts.
facts.json       Verified facts (including superseded versions) with provenance.
answers.json     Application answer bank (question, answer, consent/confirmation).
consents.json    Consent records (scope, granted, version). IP addresses omitted.
preferences.json Learned preference weights and signals.
events.json      Memory audit events (creation, confirmation, forget, ...).

This file contains your personal memory data. Store it securely.
"""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _status_value(task: TaskRun) -> str:
    return task.status.value if hasattr(task.status, "value") else str(task.status)


def _payload(task: TaskRun) -> dict[str, Any]:
    return dict(task.payload) if isinstance(task.payload, dict) else {}


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, indent=2, default=str).encode("utf-8")


def export_counts(data: dict[str, Any], consents: list[dict[str, Any]]) -> dict[str, int]:
    preferences = data.get("preferences") if isinstance(data.get("preferences"), dict) else {}
    signals = preferences.get("signals") if isinstance(preferences, dict) else []
    return {
        "facts": len(data.get("facts") or []),
        "answers": len(data.get("answers") or []),
        "consents": len(consents),
        "preference_signals": len(signals or []),
        "events": len(data.get("events") or []),
    }


def build_export_zip(
    *,
    task_id: str,
    exported_at: datetime,
    data: dict[str, Any],
    consents: list[dict[str, Any]],
) -> bytes:
    """Assemble the export ZIP in memory. Pure: no DB or storage access."""
    counts = export_counts(data, consents)
    manifest = {
        "format": EXPORT_FORMAT,
        "format_version": EXPORT_FORMAT_VERSION,
        "task_id": task_id,
        "exported_at": exported_at.isoformat(),
        "file_name": EXPORT_FILE_NAME,
        "counts": counts,
        "includes": [
            "facts.json",
            "answers.json",
            "consents.json",
            "preferences.json",
            "events.json",
            "manifest.json",
            "README.txt",
        ],
    }
    sections: list[tuple[str, bytes]] = [
        ("manifest.json", _json_bytes(manifest)),
        ("facts.json", _json_bytes(data.get("facts") or [])),
        ("answers.json", _json_bytes(data.get("answers") or [])),
        ("consents.json", _json_bytes(consents)),
        ("preferences.json", _json_bytes(data.get("preferences") or {})),
        ("events.json", _json_bytes(data.get("events") or [])),
        ("README.txt", _README.encode("utf-8")),
    ]
    # Fixed entry timestamps (from exported_at) keep the archive reproducible.
    stamp = (
        exported_at.year,
        exported_at.month,
        exported_at.day,
        exported_at.hour,
        exported_at.minute,
        exported_at.second,
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sections:
            info = zipfile.ZipInfo(filename=name, date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    return buffer.getvalue()


async def collect_consents(db: AsyncSession, user: User) -> list[dict[str, Any]]:
    """All consent records for the user, oldest first. IP is not exported."""
    rows = list(
        (
            await db.scalars(
                select(Consent)
                .where(Consent.user_id == user.id)
                .order_by(Consent.created_at.asc(), Consent.id.asc())
            )
        ).all()
    )
    return [
        {
            "id": str(row.id),
            "scope": row.scope.value if hasattr(row.scope, "value") else str(row.scope),
            "adapter_id": str(row.adapter_id) if row.adapter_id else None,
            "granted": bool(row.granted),
            "version": row.version,
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


async def _owned_export_task(db: AsyncSession, user: User, task_id: str) -> TaskRun:
    task = await db.scalar(
        select(TaskRun).where(
            TaskRun.id == task_id,
            TaskRun.task_name == EXPORT_TASK_NAME,
            TaskRun.user_id == user.id,
        )
    )
    if task is None:
        raise ApiError(404, "NOT_FOUND", "Memory export not found.")
    return task


def _expires_at(task: TaskRun) -> datetime | None:
    raw = _payload(task).get("expires_at")
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def _is_expired(task: TaskRun) -> bool:
    expires_at = _expires_at(task)
    return expires_at is not None and expires_at <= _now()


def export_download_url(task_id: str) -> str:
    return f"/api/v1/memory/export/{task_id}/download"


async def create_export_task(db: AsyncSession, user: User) -> TaskRun:
    """Record a queued export task. Commits; execution is the caller's step."""
    task_id = str(uuid4())
    task = TaskRun(
        id=task_id,
        task_name=EXPORT_TASK_NAME,
        queue=EXPORT_QUEUE,
        status=TaskStatus.queued,
        payload={"format": EXPORT_FORMAT, "file_name": EXPORT_FILE_NAME},
        user_id=str(user.id),
        correlation_id=task_id,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return task


async def _notify_ready(db: AsyncSession, task: TaskRun) -> None:
    try:
        await publish_notification(
            db,
            user_id=str(task.user_id),
            type="memory.export_ready",
            title="Your memory export is ready",
            body="Download your memory export ZIP from the Memory page.",
            payload={"task_id": str(task.id), "download_url": export_download_url(str(task.id))},
        )
    except Exception:
        pass  # Notification is best-effort; the task row is the source of truth.


async def _notify_failed(db: AsyncSession, task: TaskRun) -> None:
    try:
        await publish_notification(
            db,
            user_id=str(task.user_id),
            type="memory.export_failed",
            title="Your memory export failed",
            body="We could not build your export. Please try again.",
            payload={"task_id": str(task.id)},
        )
    except Exception:
        pass


async def run_memory_export(db: AsyncSession, task: TaskRun) -> TaskRun:
    """Execute one export task: snapshot -> ZIP -> storage -> succeeded/failed.

    Failures are recorded on the task (status/error/finished_at) and returned,
    not raised, so the ``202`` caller can poll the outcome like other tasks.
    """
    user_id = str(task.user_id) if task.user_id else None
    task.status = TaskStatus.running
    task.attempts = int(task.attempts or 0) + 1
    task.error = None
    task.started_at = _now()
    await db.commit()

    try:
        if not user_id:
            raise ValueError("Export task has no user_id.")
        await set_user_context(db, user_id)
        user = await db.get(User, user_id)
        if user is None:
            raise ValueError("Export owner not found.")
        data = await export_memory(db, user)
        consents = await collect_consents(db, user)
        exported_at = _now()
        zip_bytes = build_export_zip(
            task_id=str(task.id), exported_at=exported_at, data=data, consents=consents
        )
        file_key = f"users/{user_id}/exports/{task.id}/{EXPORT_FILE_NAME}"
        await get_storage().put(file_key, zip_bytes)

        counts = export_counts(data, consents)
        retention_days = get_settings().memory_export_retention_days
        expires_at = exported_at + timedelta(days=retention_days) if retention_days > 0 else None
        payload = _payload(task)
        payload.update(
            {
                "format": EXPORT_FORMAT,
                "file_name": EXPORT_FILE_NAME,
                "file_key": file_key,
                "content_hash": hashlib.sha256(zip_bytes).hexdigest(),
                "counts": counts,
                "exported_at": exported_at.isoformat(),
                "expires_at": _iso(expires_at),
            }
        )
        task.payload = payload
        task.status = TaskStatus.succeeded
        task.error = None
        task.finished_at = _now()
        # Audit after the snapshot so events.json is the as-of-export view;
        # this export's own event appears in subsequent exports/provenance.
        db.add(
            MemoryEvent(
                user_id=user_id,
                type="export.created",
                entity="export",
                entity_id=str(task.id),
                payload={"counts": counts, "file_name": EXPORT_FILE_NAME},
            )
        )
        await db.commit()
        await db.refresh(task)
    except Exception as exc:
        task.status = TaskStatus.failed
        task.error = str(exc)[:500]
        task.finished_at = _now()
        if user_id:
            db.add(
                MemoryEvent(
                    user_id=user_id,
                    type="export.failed",
                    entity="export",
                    entity_id=str(task.id),
                    payload={"error": task.error},
                )
            )
        await db.commit()
        await db.refresh(task)
        await _notify_failed(db, task)
        return task

    await _notify_ready(db, task)
    return task


async def run_memory_export_by_id(db: AsyncSession, task_id: str) -> TaskRun:
    """Worker entrypoint: load the task row, then execute it."""
    task = await db.get(TaskRun, task_id)
    if task is None or task.task_name != EXPORT_TASK_NAME:
        raise ApiError(404, "NOT_FOUND", "Memory export not found.")
    return await run_memory_export(db, task)


async def request_memory_export(db: AsyncSession, user: User) -> TaskRun:
    """Create + execute an export (inline, house pattern). Returns the task."""
    task = await create_export_task(db, user)
    return await run_memory_export(db, task)


async def get_export_status(db: AsyncSession, user: User, task_id: str) -> dict[str, Any]:
    task = await _owned_export_task(db, user, task_id)
    payload = _payload(task)
    counts = payload.get("counts") if isinstance(payload.get("counts"), dict) else None
    download_url: str | None = None
    if _status_value(task) == TaskStatus.succeeded.value and not _is_expired(task):
        download_url = export_download_url(str(task.id))
    return {
        "task_id": str(task.id),
        "status": _status_value(task),
        "download_url": download_url,
        "expires_at": _iso(_expires_at(task)),
        "counts": counts,
        "error": task.error,
        "created_at": _iso(task.created_at),
        "started_at": _iso(task.started_at),
        "finished_at": _iso(task.finished_at),
    }


async def download_export(db: AsyncSession, user: User, task_id: str) -> tuple[bytes, str]:
    """Return the ZIP bytes for a succeeded, unexpired, owned export."""
    task = await _owned_export_task(db, user, task_id)
    status = _status_value(task)
    if status != TaskStatus.succeeded.value:
        raise ApiError(
            409,
            "EXPORT_NOT_READY",
            f"Export is {status}; the ZIP is available only after it succeeds.",
        )
    if _is_expired(task):
        # Opportunistic cleanup keeps expired ZIPs from lingering past retention.
        await purge_expired_exports(db, now=_now())
        raise ApiError(410, "EXPORT_EXPIRED", "This export download has expired.")
    file_key = _payload(task).get("file_key")
    if not isinstance(file_key, str) or not file_key:
        raise ApiError(404, "NOT_FOUND", "Export file is no longer available.")
    try:
        data = await get_storage().get(file_key)
    except Exception as exc:
        raise ApiError(404, "NOT_FOUND", "Export file is no longer available.") from exc
    return data, EXPORT_FILE_NAME


async def purge_expired_exports(
    db: AsyncSession, *, now: datetime | None = None
) -> dict[str, int]:
    """Delete expired export ZIP objects and clear their storage keys.

    The task row stays as the audit/status record; only the downloadable object
    is removed after ``expires_at``.
    """
    moment = now or _now()
    rows = list(
        (
            await db.scalars(
                select(TaskRun).where(
                    TaskRun.task_name == EXPORT_TASK_NAME,
                    TaskRun.status == TaskStatus.succeeded,
                )
            )
        ).all()
    )
    checked = 0
    purged = 0
    storage = get_storage()
    for task in rows:
        payload = _payload(task)
        expires_at = _expires_at(task)
        file_key = payload.get("file_key")
        if expires_at is None or expires_at > moment:
            continue
        if not isinstance(file_key, str) or not file_key:
            continue
        checked += 1
        try:
            await storage.delete(file_key)
        except Exception:
            # Keep the key so a later sweep can retry; never fail the whole job.
            continue
        payload["file_key"] = None
        payload["purged_at"] = moment.isoformat()
        task.payload = payload
        purged += 1
    if purged:
        await db.commit()
    return {"checked": checked, "purged": purged}
