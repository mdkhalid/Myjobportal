from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

import httpx

from app.integrations.llm.base import LLMProvider, LLMResult, LLMUnavailableError

_API_VERSION = "2023-06-01"
_MAX_TOKENS = 4096
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def extract_json_object(text: str) -> str:
    """Return the JSON object substring from an LLM response.

    Anthropic has no JSON mode, so responses may be fenced or prefixed with
    prose. We strip fences, then take the first balanced {...} span.
    """
    stripped = text.strip()
    fenced = _FENCE_RE.search(stripped)
    if fenced:
        stripped = fenced.group(1).strip()
    start = stripped.find("{")
    if start < 0:
        raise LLMUnavailableError("Anthropic response contains no JSON object.")
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(stripped)):
        char = stripped[index]
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return stripped[start : index + 1]
    raise LLMUnavailableError("Anthropic response JSON object is unbalanced.")


class AnthropicProvider(LLMProvider):
    """Anthropic Messages API client with JSON-object extraction.

    Chat only: Anthropic offers no embeddings API, so ``embed`` always
    raises ``LLMUnavailableError`` and the gateway routes embeddings to
    OpenAI. JSON is enforced by instruction + prefill (``{``) and parsed
    defensively; callers still validate/fall back as with OpenAI.
    """

    name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.anthropic.com/v1",
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
        max_tokens: int = _MAX_TOKENS,
    ) -> None:
        if not api_key:
            raise LLMUnavailableError("Anthropic API key is not configured.")
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._transport = transport
        self._max_tokens = max_tokens

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._api_key,
            "anthropic-version": _API_VERSION,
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
            raise LLMUnavailableError(f"Anthropic request failed: {exc}") from exc
        if response.status_code >= 400:
            raise LLMUnavailableError(
                f"Anthropic returned HTTP {response.status_code}: {response.text[:300]}"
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
            "/messages",
            {
                "model": model,
                "max_tokens": self._max_tokens,
                "temperature": temperature,
                "system": system,
                "messages": [
                    {"role": "user", "content": user},
                    {"role": "assistant", "content": "{"},
                ],
            },
        )
        try:
            blocks = data["content"]
            text = "".join(
                str(block.get("text", "")) for block in blocks if isinstance(block, dict)
            )
        except (KeyError, TypeError) as exc:
            raise LLMUnavailableError("Anthropic response missing content blocks.") from exc
        content = extract_json_object("{" + text)
        try:
            json.loads(content)
        except json.JSONDecodeError as exc:
            raise LLMUnavailableError("Anthropic response is not valid JSON.") from exc
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        return LLMResult(
            content=content,
            model=model,
            provider=self.name,
            tokens_in=usage.get("input_tokens") if usage else None,
            tokens_out=usage.get("output_tokens") if usage else None,
            usage=dict(usage or {}),
        )

    async def embed(self, texts: Sequence[str], *, model: str) -> list[list[float]]:
        raise LLMUnavailableError(
            "Anthropic offers no embeddings API; configure EMBEDDING_PROVIDER=openai."
        )
