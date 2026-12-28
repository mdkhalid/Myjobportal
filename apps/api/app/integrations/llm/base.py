from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any


class LLMUnavailableError(Exception):
    """Raised when no provider is configured or a call fails.

    Callers catch this and fall back to the deterministic path, so a missing
    key, timeout, or provider outage never breaks the user journey.
    """


class LLMResult:
    """One chat completion: parsed JSON content plus usage accounting."""

    def __init__(
        self,
        content: str,
        *,
        model: str,
        provider: str,
        tokens_in: int | None = None,
        tokens_out: int | None = None,
        usage: dict[str, Any] | None = None,
    ) -> None:
        self.content = content
        self.model = model
        self.provider = provider
        self.tokens_in = tokens_in
        self.tokens_out = tokens_out
        self.usage = usage or {}

    def json(self) -> Any:
        return json.loads(self.content)


class LLMProvider(ABC):
    """Provider-agnostic chat + embedding surface (LLD §10)."""

    name: str = ""

    @abstractmethod
    async def chat_json(
        self,
        *,
        system: str,
        user: str,
        model: str,
        temperature: float = 0.0,
    ) -> LLMResult:
        """Return a JSON-mode chat completion or raise LLMUnavailableError."""
        raise NotImplementedError

    @abstractmethod
    async def embed(self, texts: Sequence[str], *, model: str) -> list[list[float]]:
        """Return one embedding vector per input text, or raise."""
        raise NotImplementedError

    @staticmethod
    def cache_key(
        provider: str, model: str, system: str, user: str, temperature: float
    ) -> str:
        raw = json.dumps(
            {
                "provider": provider,
                "model": model,
                "system": system,
                "user": user,
                "temperature": temperature,
            },
            sort_keys=True,
        )
        return hashlib.sha256(raw.encode()).hexdigest()
