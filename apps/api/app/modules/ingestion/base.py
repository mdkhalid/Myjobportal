from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from app.modules.ingestion.dto import JobDTO


class JobSourceAdapter(ABC):
    name: str

    @abstractmethod
    def fetch(self, cursor: str | None = None) -> AsyncIterator[JobDTO]: ...
