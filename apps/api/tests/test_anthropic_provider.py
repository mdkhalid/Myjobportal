import json

import httpx
import pytest

from app.core.config import get_settings
from app.integrations.llm.anthropic_provider import AnthropicProvider, extract_json_object
from app.integrations.llm.base import LLMUnavailableError
from app.integrations.llm.gateway import chat_model_for, chat_provider


def _provider(handler) -> AnthropicProvider:  # type: ignore[no-untyped-def]
    transport = httpx.MockTransport(handler)
    return AnthropicProvider(api_key="test-key", transport=transport)


def test_extract_json_object_handles_fences_prefix_and_braces_in_strings() -> None:
    assert extract_json_object('{"a": 1}') == '{"a": 1}'
    assert extract_json_object('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert extract_json_object('Here you go: {"a": "} tricky"} done') == '{"a": "} tricky"}'
    with pytest.raises(LLMUnavailableError):
        extract_json_object("no object here")


@pytest.mark.asyncio
async def test_anthropic_chat_json_prefills_and_parses() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/messages")
        assert request.headers["x-api-key"] == "test-key"
        assert request.headers["anthropic-version"] == "2023-06-01"
        body = json.loads(request.content)
        assert body["system"] == "sys"
        assert body["messages"][0] == {"role": "user", "content": "usr"}
        assert body["messages"][1] == {"role": "assistant", "content": "{"}
        assert body["max_tokens"] > 0
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": '"ok": true, "n": 2}'}],
                "usage": {"input_tokens": 13, "output_tokens": 9},
            },
        )

    result = await _provider(handler).chat_json(
        system="sys", user="usr", model="claude-haiku-4-5"
    )
    assert result.json() == {"ok": True, "n": 2}
    assert result.tokens_in == 13
    assert result.tokens_out == 9
    assert result.provider == "anthropic"


@pytest.mark.asyncio
async def test_anthropic_embed_raises_unavailable() -> None:
    with pytest.raises(LLMUnavailableError):
        await _provider(lambda request: httpx.Response(200, json={})).embed(
            ["x"], model="claude-haiku-4-5"
        )


@pytest.mark.asyncio
async def test_anthropic_http_error_raises_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    with pytest.raises(LLMUnavailableError):
        await _provider(handler).chat_json(system="s", user="u", model="claude-haiku-4-5")


def test_anthropic_requires_key() -> None:
    with pytest.raises(LLMUnavailableError):
        AnthropicProvider(api_key="")


def test_chat_model_for_resolves_per_provider() -> None:
    assert chat_model_for("openai") == get_settings().llm_chat_model
    assert chat_model_for("anthropic") == get_settings().anthropic_chat_model
    assert chat_model_for("anthropic", strong=True) == get_settings().anthropic_strong_model


def test_gateway_selects_configured_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_primary", "anthropic")
    monkeypatch.setattr(settings, "llm_fallback", "openai")
    monkeypatch.setattr(settings, "anthropic_api_key", "anthropic-key")
    monkeypatch.setattr(settings, "openai_api_key", "")

    provider = chat_provider()
    assert provider.name == "anthropic"

    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings, "openai_api_key", "openai-key")
    assert chat_provider().name == "openai"
