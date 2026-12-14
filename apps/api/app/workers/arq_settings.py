from __future__ import annotations

from typing import Any

from arq import cron
from arq.connections import RedisSettings

from app.core.config import get_settings
from app.db.session import async_session_factory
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


class WorkerSettings:
    functions = [parse_resume_task, evaluate_saved_searches_task]
    cron_jobs = [
        cron(evaluate_saved_searches_task, minute={0, 30}, unique=True),
    ]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = get_settings().worker_concurrency
    max_tries = get_settings().arq_max_tries
    job_timeout = 900
