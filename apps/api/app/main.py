from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import ApiError, api_error_handler
from app.core.logging import configure_logging, get_logger
from app.modules.admin.router import router as admin_router
from app.modules.agent.router import router as agent_router
from app.modules.applications.router import router as applications_router
from app.modules.auth.router import router as auth_router
from app.modules.batches.router import router as batches_router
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
    configure_logging()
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
        request.state.request_id = str(uuid4())
        logger.info(
            "request method=%s path=%s id=%s",
            request.method,
            request.url.path,
            request.state.request_id,
        )
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    app.add_exception_handler(ApiError, api_error_handler)

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> dict[str, Any]:
        return {"status": "ready"}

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
    app.include_router(portals_router, prefix="/api/v1")
    app.include_router(consents_router, prefix="/api/v1")
    app.include_router(portals_admin_router, prefix="/api/v1")
    app.include_router(saved_searches_router, prefix="/api/v1")
    app.include_router(usage_router, prefix="/api/v1")
    app.include_router(usage_admin_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/api/v1")
    return app


app = create_app()
