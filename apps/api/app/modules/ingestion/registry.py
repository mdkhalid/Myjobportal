from __future__ import annotations

from app.core.errors import ApiError
from app.modules.ingestion.base import JobSourceAdapter
from app.modules.ingestion.remoteok import RemoteOKAdapter
from app.modules.ingestion.remotive import RemotiveAdapter

_ADAPTERS: dict[str, type[JobSourceAdapter]] = {
    "remoteok": RemoteOKAdapter,
    "remotive": RemotiveAdapter,
}


def get_adapter(name: str) -> JobSourceAdapter:
    cls = _ADAPTERS.get(name.lower())
    if cls is None:
        raise ApiError(404, "NOT_FOUND", f"Unknown job source: {name}")
    return cls()


def list_adapter_names() -> list[str]:
    return sorted(_ADAPTERS.keys())
