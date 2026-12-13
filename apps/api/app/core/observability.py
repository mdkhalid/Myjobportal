"""Phase 0 observability baseline.

Traces/metrics are wired in later phases. This module provides the
request-id helper and no-op hooks so call sites stay stable.
"""

from typing import Any


def start_trace(correlation_id: str) -> dict[str, Any]:
    return {"correlation_id": correlation_id}


def record_metric(name: str, value: float | int = 1, **tags: Any) -> None:
    _ = (name, value, tags)
