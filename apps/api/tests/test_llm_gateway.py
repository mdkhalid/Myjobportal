import json

import httpx
import pytest

from app.integrations.llm.base import LLMUnavailableError
from app.integrations.llm.openai_provider import OpenAIProvider
from app.integrations.vector.base import cosine_similarity, fuse_scores


def _provider(handler) -> OpenAIProvider:  # type: ignore[no-untyped-def]
    transport = httpx.MockTransport(handler)
    return OpenAIProvider(api_key="test-key", transport=transport)


@pytest.mark.asyncio
async def test_openai_chat_json_parses_content_and_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["response_format"] == {"type": "json_object"}
        assert body["model"] == "gpt-4o-mini"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "{\"ok\": true}"}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7},
            },
        )

    result = await _provider(handler).chat_json(
        system="sys", user="usr", model="gpt-4o-mini"
    )
    assert result.json() == {"ok": True}
    assert result.tokens_in == 11
    assert result.tokens_out == 7
    assert result.provider == "openai"


@pytest.mark.asyncio
async def test_openai_embed_preserves_order() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["input"] == ["alpha", "beta"]
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.0, 1.0]},
                    {"index": 0, "embedding": [1.0, 0.0]},
                ]
            },
        )

    vectors = await _provider(handler).embed(["alpha", "beta"], model="text-embedding-3-small")
    assert vectors == [[1.0, 0.0], [0.0, 1.0]]


@pytest.mark.asyncio
async def test_openai_http_error_raises_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    with pytest.raises(LLMUnavailableError):
        await _provider(handler).embed(["x"], model="text-embedding-3-small")


def test_openai_provider_requires_key() -> None:
    with pytest.raises(LLMUnavailableError):
        OpenAIProvider(api_key="")


def test_cosine_similarity_basics() -> None:
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine_similarity([1.0, 0.0], [1.0]) == 0.0
    assert cosine_similarity([], []) == 0.0


def test_fuse_scores_blends_and_clamps() -> None:
    blended = fuse_scores(
        deterministic={"a": 80.0, "b": 40.0},
        vector_similarity={"a": 1.0, "b": 0.0},
        vector_weight=0.35,
    )
    assert blended["a"] == pytest.approx(0.65 * 80 + 0.35 * 100)
    assert blended["b"] == pytest.approx(0.65 * 40)

    clamped = fuse_scores(
        deterministic={"a": 50.0},
        vector_similarity={"a": 2.0},
        vector_weight=5.0,
    )
    assert clamped["a"] == pytest.approx(100.0)
