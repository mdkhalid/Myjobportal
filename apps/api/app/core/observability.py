"""Observability baseline (Phase 0 hardening).

Sentry is enabled only when ``SENTRY_DSN`` is configured. Traces/metrics
hooks remain lightweight so call sites stay stable.
"""

from typing import Any

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)
_sentry_enabled = False


def init_observability(settings: Settings) -> None:
    """Initialize optional error reporting/tracing integrations."""
    global _sentry_enabled
    dsn = (settings.sentry_dsn or "").strip()
    if not dsn:
        _sentry_enabled = False
        return
    try:
        import sentry_sdk
    except Exception:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed; skipping Sentry init")
        _sentry_enabled = False
        return
    init_kwargs: dict[str, Any] = {
        "dsn": dsn,
        "environment": settings.env,
        "traces_sample_rate": max(0.0, float(settings.sentry_traces_sample_rate)),
        "send_default_pii": False,
    }
    sentry_sdk.init(**init_kwargs)
    _sentry_enabled = True
    logger.info("Sentry initialized")


def capture_exception(exc: BaseException) -> None:
    if not _sentry_enabled:
        return
    try:
        import sentry_sdk

        sentry_sdk.capture_exception(exc)
    except Exception:
        return


def start_trace(correlation_id: str) -> dict[str, Any]:
    return {"correlation_id": correlation_id}


def record_metric(name: str, value: float | int = 1, **tags: Any) -> None:
    _ = (name, value, tags)
