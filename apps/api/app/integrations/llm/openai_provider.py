from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import httpx

from app.integrations.llm.base import LLMProvider, LLMResult, LLMUnavailableError


class OpenAIProvider(LLMProvider):
    """Minimal OpenAI-compatible client (chat JSON mode + embeddings).

    Uses plain httpx so the gateway adds no SDK dependency and stays
    swappable for any OpenAI-compatible endpoint (base URL configurable).
    """

    name = "openai"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise LLMUnavailableError("OpenAI API key is not configured.")
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                headers=self._headers(),
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                response = await client.post(path, json=payload)
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(f"OpenAI request failed: {exc}") from exc
        if response.status_code >= 400:
            raise LLMUnavailableError(
                f"OpenAI returned HTTP {response.status_code}: {response.text[:300]}"
            )
        data: dict[str, Any] = response.json()
        return data

    async def chat_json(
        self,
        *,
        system: str,
        user: str,
        model: str,
        temperature: float = 0.0,
    ) -> LLMResult:
        data = await self._post(
            "/chat/completions",
            {
                "model": model,
                "temperature": temperature,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
        )
        try:
            content = str(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMUnavailableError("OpenAI response missing choices[0].message.") from exc
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        return LLMResult(
            content=content,
            model=model,
            provider=self.name,
            tokens_in=usage.get("prompt_tokens") if usage else None,
            tokens_out=usage.get("completion_tokens") if usage else None,
            usage=dict(usage or {}),
        )

    async def embed(self, texts: Sequence[str], *, model: str) -> list[list[float]]:
        if not texts:
            return []
        data = await self._post(
            "/embeddings",
            {"model": model, "input": [str(text)[:8192] for text in texts]},
        )
        try:
            rows = sorted(data["data"], key=lambda row: int(row["index"]))
            return [[float(value) for value in row["embedding"]] for row in rows]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMUnavailableError("OpenAI embeddings response malformed.") from exc
