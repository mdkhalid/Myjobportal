from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import TaskRun, TaskStatus, User
from app.db.session import get_db
from app.modules.admin.audit import record_audit
from app.modules.portals.service import require_admin
from app.modules.resumes.service import parse_resume_id
from app.modules.users.router import get_current_user_obj, get_read_db_for_current_user

router = APIRouter(prefix="/tasks", tags=["tasks"])
admin_router = APIRouter(prefix="/admin/tasks", tags=["admin"])

# Task types with a registered, safe replay handler. Replay never executes
# arbitrary payloads: only these known idempotent handlers are allowed.
REPLAY_HANDLERS = {"parse_resume": "parse_resume_id"}
REPLAYABLE_STATUSES = {TaskStatus.failed, TaskStatus.dead}
FINISHED_STATUSES = {TaskStatus.succeeded}
IN_FLIGHT_STATUSES = {TaskStatus.queued, TaskStatus.running}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _status_value(task: TaskRun) -> str:
    return task.status.value if hasattr(task.status, "value") else str(task.status)


def _task_out(task: TaskRun, *, payload: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": str(task.id),
        "task_name": task.task_name,
        "queue": task.queue,
        "status": _status_value(task),
        "user_id": str(task.user_id) if task.user_id else None,
        "attempts": int(task.attempts or 0),
        "error": task.error,
        "correlation_id": task.correlation_id,
        "created_at": _iso(task.created_at),
        "started_at": _iso(task.started_at),
        "finished_at": _iso(task.finished_at),
    }
    if payload:
        data["payload"] = task.payload if isinstance(task.payload, dict) else {}
    return data


@router.get("/{task_id}")
async def get_task_endpoint(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, object]:
    _ = current_user
    task = await db.get(TaskRun, task_id)
    if task is None:
        raise ApiError(404, "NOT_FOUND", "Task not found.")
    status = _status_value(task)
    return {
        "id": str(task.id),
        "name": task.task_name,
        "status": status,
        "progress": 100 if status == "succeeded" else 0,
        "stage": status,
        "error": task.error,
    }


async def _admin_task_or_404(db: AsyncSession, admin: User, task_id: str) -> TaskRun:
    require_admin(admin)
    task = await db.get(TaskRun, task_id)
    if task is None:
        raise ApiError(404, "NOT_FOUND", "Task not found.")
    return task


async def admin_list_tasks(
    db: AsyncSession,
    admin: User,
    *,
    status: str | None = None,
    task_name: str | None = None,
    user_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    require_admin(admin)
    stmt = select(TaskRun)
    if status:
        try:
            parsed_status = TaskStatus(status)
        except ValueError as exc:
            raise ApiError(422, "VALIDATION_ERROR", f"Invalid task status: {status}") from exc
        stmt = stmt.where(TaskRun.status == parsed_status)
    if task_name:
        stmt = stmt.where(TaskRun.task_name == task_name)
    if user_id:
        stmt = stmt.where(TaskRun.user_id == user_id)
    stmt = stmt.order_by(TaskRun.created_at.desc()).limit(min(max(limit, 1), 200))
    rows = (await db.scalars(stmt)).all()
    return [_task_out(task) for task in rows]


async def admin_get_task(db: AsyncSession, admin: User, task_id: str) -> dict[str, Any]:
    task = await _admin_task_or_404(db, admin, task_id)
    return _task_out(task, payload=True)


async def replay_task(db: AsyncSession, admin: User, task_id: str) -> TaskRun:
    """Re-run a failed/dead task through its registered handler.

    State guards make replay idempotent: succeeded and in-flight tasks are
    never re-run, and only allowlisted task types have handlers. Every replay
    attempt is appended to ``payload.replays`` as an admin audit trail.
    """
    task = await _admin_task_or_404(db, admin, task_id)
    status = _status_value(task)

    if status in {s.value for s in IN_FLIGHT_STATUSES}:
        raise ApiError(409, "TASK_NOT_FINISHED", f"Task is {status}; wait for it to finish.")
    if status in {s.value for s in FINISHED_STATUSES}:
        raise ApiError(
            409, "TASK_ALREADY_SUCCEEDED", "Succeeded tasks are not replayed."
        )
    if status not in {s.value for s in REPLAYABLE_STATUSES}:
        raise ApiError(409, "INVALID_STATE", f"Cannot replay a {status} task.")
    if task.task_name not in REPLAY_HANDLERS:
        raise ApiError(
            409,
            "REPLAY_UNSUPPORTED",
            f"No replay handler registered for task type: {task.task_name}.",
        )

    payload = dict(task.payload) if isinstance(task.payload, dict) else {}
    resume_id = payload.get("resume_id")
    if not resume_id:
        raise ApiError(409, "REPLAY_UNSUPPORTED", "Task payload has no resume_id to replay.")

    raw_replays = payload.get("replays")
    replays: list[Any] = list(raw_replays) if isinstance(raw_replays, list) else []
    audit: dict[str, Any] = {
        "at": _iso(_now()),
        "by": str(admin.id),
        "from_status": status,
        "ok": None,
    }
    replays.append(audit)
    payload["replays"] = replays

    task.status = TaskStatus.running
    task.attempts = int(task.attempts or 0) + 1
    task.error = None
    if task.started_at is None:
        task.started_at = _now()
    task.payload = payload
    await db.commit()

    try:
        await parse_resume_id(db, str(resume_id))
    except Exception as exc:  # handler failure: record + audit, then surface
        task.status = TaskStatus.failed
        message = str(exc)[:500]
        task.error = message
        task.finished_at = _now()
        audit["ok"] = False
        audit["error"] = message
        payload["replays"] = replays
        task.payload = dict(payload)
        await record_audit(
            db,
            actor_id=str(admin.id),
            action="task.replayed",
            entity="task_run",
            entity_id=str(task.id),
            metadata={
                "task_name": task.task_name,
                "from_status": status,
                "ok": False,
                "error": message,
            },
        )
        await db.commit()
        raise

    task.status = TaskStatus.succeeded
    task.error = None
    task.finished_at = _now()
    audit["ok"] = True
    payload["replays"] = replays
    task.payload = dict(payload)
    await record_audit(
        db,
        actor_id=str(admin.id),
        action="task.replayed",
        entity="task_run",
        entity_id=str(task.id),
        metadata={"task_name": task.task_name, "from_status": status, "ok": True},
    )
    await db.commit()
    await db.refresh(task)
    return task


@admin_router.get("")
async def admin_list_tasks_endpoint(
    status: str | None = Query(default=None),
    task_name: str | None = Query(default=None),
    user_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> list[dict[str, Any]]:
    return await admin_list_tasks(
        db,
        current_user,
        status=status,
        task_name=task_name,
        user_id=user_id,
        limit=limit,
    )


@admin_router.get("/{task_id}")
async def admin_get_task_endpoint(
    task_id: str,
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, Any]:
    return await admin_get_task(db, current_user, task_id)


@admin_router.post("/{task_id}/replay")
async def admin_replay_task_endpoint(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, Any]:
    task = await replay_task(db, current_user, task_id)
    return _task_out(task, payload=True)
