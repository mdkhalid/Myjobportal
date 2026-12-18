from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.logging import get_logger
from app.core.observability import capture_exception

logger = get_logger(__name__)


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


def error_body(
    code: str,
    message: str,
    request_id: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "request_id": request_id,
        }
    }


async def api_error_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    if not isinstance(exc, ApiError):
        logger.exception(
            "unhandled_exception",
            extra={
                "request_id": request_id,
                "path": request.url.path,
                "error_code": "INTERNAL_ERROR",
            },
        )
        capture_exception(exc)
        return JSONResponse(
            status_code=500,
            content=error_body("INTERNAL_ERROR", "Internal server error", request_id),
        )
    if exc.status_code >= 500:
        logger.error(
            "api_error code=%s status=%s path=%s",
            exc.code,
            exc.status_code,
            request.url.path,
            extra={"request_id": request_id, "error_code": exc.code},
        )
        capture_exception(exc)
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(exc.code, exc.message, request_id, exc.details),
    )
