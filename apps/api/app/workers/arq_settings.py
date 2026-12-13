from __future__ import annotations

from typing import Any

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.db.session import async_session_factory
from app.modules.resumes.service import parse_resume_id


async def parse_resume_task(ctx: dict[str, Any], resume_id: str) -> None:
    _ = ctx
    async with async_session_factory() as db:
        await parse_resume_id(db, resume_id)


class WorkerSettings:
    functions = [parse_resume_task]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = get_settings().worker_concurrency
    max_tries = get_settings().arq_max_tries
    job_timeout = 900
