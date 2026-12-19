from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from app.modules.ingestion.dto import JobDTO


class JobSourceAdapter(ABC):
    name: str
    # Newly added adapters opt in so the environment-scoped ``new_sources``
    # feature flag gates rollout (fail-closed until explicitly enabled).
    requires_new_sources_flag: bool = False

    @abstractmethod
    def fetch(self, cursor: str | None = None) -> AsyncIterator[JobDTO]: ...
