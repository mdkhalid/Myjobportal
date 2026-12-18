from __future__ import annotations

from typing import Any

from arq import cron
from arq.connections import RedisSettings

from app.core.config import get_settings
from app.db.session import async_session_factory
from app.modules.memory.export import purge_expired_exports, run_memory_export_by_id
from app.modules.notifications.service import send_match_digests
from app.modules.portals.service import purge_expired_portal_sessions
from app.modules.resumes.service import parse_resume_id
from app.modules.saved_searches.service import evaluate_all_saved_searches


async def parse_resume_task(ctx: dict[str, Any], resume_id: str) -> None:
    _ = ctx
    async with async_session_factory() as db:
        await parse_resume_id(db, resume_id)


async def evaluate_saved_searches_task(ctx: dict[str, Any]) -> dict[str, int]:
    _ = ctx
    async with async_session_factory() as db:
        result = await evaluate_all_saved_searches(db)
        return result.model_dump()


async def export_memory_task(ctx: dict[str, Any], task_id: str) -> str:
    _ = ctx
    async with async_session_factory() as db:
        task = await run_memory_export_by_id(db, task_id)
        return str(task.status.value if hasattr(task.status, "value") else task.status)


async def send_notification_digests_task(ctx: dict[str, Any]) -> dict[str, int]:
    _ = ctx
    async with async_session_factory() as db:
        return await send_match_digests(db)


async def purge_portal_sessions_task(ctx: dict[str, Any]) -> dict[str, int]:
    _ = ctx
    async with async_session_factory() as db:
        return await purge_expired_portal_sessions(db)


async def purge_memory_exports_task(ctx: dict[str, Any]) -> dict[str, int]:
    _ = ctx
    async with async_session_factory() as db:
        return await purge_expired_exports(db)


class WorkerSettings:
    functions = [
        parse_resume_task,
        evaluate_saved_searches_task,
        export_memory_task,
        send_notification_digests_task,
        purge_portal_sessions_task,
        purge_memory_exports_task,
    ]
    cron_jobs = [
        cron(evaluate_saved_searches_task, minute={0, 30}, unique=True),
        cron(
            send_notification_digests_task,
            hour={get_settings().notification_digest_hour_utc},
            minute={0},
            unique=True,
        ),
        cron(purge_portal_sessions_task, minute={15}, unique=True),
        cron(purge_memory_exports_task, minute={45}, unique=True),
    ]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = get_settings().worker_concurrency
    max_tries = get_settings().arq_max_tries
    job_timeout = 900
