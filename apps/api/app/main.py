import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import ApiError, api_error_handler
from app.core.logging import configure_logging, get_logger, request_id_ctx
from app.core.observability import capture_exception, init_observability
from app.modules.admin.router import router as admin_router
from app.modules.agent.router import router as agent_router
from app.modules.applications.router import router as applications_router
from app.modules.auth.router import router as auth_router
from app.modules.batches.router import router as batches_router
from app.modules.billing.router import admin_router as billing_admin_router
from app.modules.billing.router import router as billing_router
from app.modules.billing.router import webhook_router as billing_webhook_router
from app.modules.career.router import router as career_router
from app.modules.generation.router import router as generation_router
from app.modules.ingestion.router import router as ingestion_router
from app.modules.jobs.router import router as jobs_router
from app.modules.matching.router import router as matching_router
from app.modules.matching.tasks_router import admin_router as tasks_admin_router
from app.modules.matching.tasks_router import router as tasks_router
from app.modules.memory.router import router as memory_router
from app.modules.notifications.router import router as notifications_router
from app.modules.portals.router import admin_router as portals_admin_router
from app.modules.portals.router import consents_router
from app.modules.portals.router import router as portals_router
from app.modules.resumes.router import router as resumes_router
from app.modules.saved_searches.router import router as saved_searches_router
from app.modules.usage.router import admin_router as usage_admin_router
from app.modules.usage.router import router as usage_router
from app.modules.users.router import router as users_router

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    init_observability(settings)
    app = FastAPI(title="MyJobPortal API", version="0.1.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        request.state.request_id = request_id
        token = request_id_ctx.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "request_complete",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    app.add_exception_handler(ApiError, api_error_handler)

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict[str, Any]:
        from sqlalchemy import text

        from app.db.session import async_session_factory

        try:
            async with async_session_factory() as session:
                await session.execute(text("SELECT 1"))
        except Exception as exc:
            logger.exception("readyz_failed")
            capture_exception(exc)
            return {"status": "not_ready", "database": "error"}
        return {"status": "ready", "database": "ok"}

    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(resumes_router, prefix="/api/v1")
    app.include_router(jobs_router, prefix="/api/v1")
    app.include_router(ingestion_router, prefix="/api/v1")
    app.include_router(matching_router, prefix="/api/v1")
    app.include_router(notifications_router, prefix="/api/v1")
    app.include_router(tasks_router, prefix="/api/v1")
    app.include_router(tasks_admin_router, prefix="/api/v1")
    app.include_router(generation_router, prefix="/api/v1")
    app.include_router(applications_router, prefix="/api/v1")
    app.include_router(memory_router, prefix="/api/v1")
    app.include_router(agent_router, prefix="/api/v1")
    app.include_router(batches_router, prefix="/api/v1")
    app.include_router(billing_router, prefix="/api/v1")
    app.include_router(billing_webhook_router, prefix="/api/v1")
    app.include_router(billing_admin_router, prefix="/api/v1")
    app.include_router(portals_router, prefix="/api/v1")
    app.include_router(consents_router, prefix="/api/v1")
    app.include_router(portals_admin_router, prefix="/api/v1")
    app.include_router(saved_searches_router, prefix="/api/v1")
    app.include_router(usage_router, prefix="/api/v1")
    app.include_router(usage_admin_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/api/v1")
    app.include_router(career_router, prefix="/api/v1")
    return app


app = create_app()
