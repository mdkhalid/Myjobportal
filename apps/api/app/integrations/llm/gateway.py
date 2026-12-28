"""Provider-agnostic LLM gateway (LLD §10, HLD §LLM gateway).

Selection rules:
- Primary provider comes from ``LLM_PRIMARY`` (openai | anthropic), fallback
  from ``LLM_FALLBACK``; the first configured provider wins.
- Embeddings route to ``EMBEDDING_PROVIDER`` (openai; Anthropic has none).
- Model names are provider-specific: callers pass the configured model for
  the selected provider via ``chat_model_for`` / ``strong_model_for``.
- Everything fails closed to ``LLMUnavailableError``; callers fall back to
  the deterministic path. ``llm_enabled`` / ``embeddings_enabled`` require a
  configured key, so keyless deployments behave exactly as before.
"""

from __future__ import annotations

from functools import lru_cache

from app.core.config import get_settings
from app.integrations.llm.anthropic_provider import AnthropicProvider
from app.integrations.llm.base import LLMProvider, LLMUnavailableError
from app.integrations.llm.openai_provider import OpenAIProvider


def _openai_provider() -> OpenAIProvider | None:
    settings = get_settings()
    if not settings.openai_api_key:
        return None
    return OpenAIProvider(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
    )


def _anthropic_provider() -> AnthropicProvider | None:
    settings = get_settings()
    if not settings.anthropic_api_key:
        return None
    return AnthropicProvider(
        api_key=settings.anthropic_api_key,
        base_url=settings.anthropic_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
    )


def _provider_by_name(name: str) -> LLMProvider | None:
    if name == "openai":
        return _openai_provider()
    if name == "anthropic":
        return _anthropic_provider()
    return None


def chat_provider() -> LLMProvider:
    """Return the configured primary chat provider or raise unavailable."""
    settings = get_settings()
    order = [name.strip().lower() for name in (settings.llm_primary, settings.llm_fallback)]
    for name in order:
        if not name:
            continue
        provider = _provider_by_name(name)
        if provider is not None:
            return provider
        if name not in ("openai", "anthropic"):
            raise LLMUnavailableError(f"Unknown LLM provider: {name}")
    raise LLMUnavailableError("No LLM provider configured (missing API key).")


def chat_model_for(provider_name: str, *, strong: bool = False) -> str:
    """Resolve the configured model name for a provider (per-provider keys)."""
    settings = get_settings()
    if provider_name.strip().lower() == "anthropic":
        return settings.anthropic_strong_model if strong else settings.anthropic_chat_model
    return settings.llm_strong_model if strong else settings.llm_chat_model


def embedding_provider() -> LLMProvider:
    settings = get_settings()
    name = settings.embedding_provider.strip().lower()
    if name == "openai":
        provider = _openai_provider()
        if provider is not None:
            return provider
    raise LLMUnavailableError(f"Embedding provider not configured: {name}")


def llm_enabled() -> bool:
    """Chat paths are on when a key is configured (kill-switch flags are
    checked by each consumer)."""
    settings = get_settings()
    return bool(settings.openai_api_key or settings.anthropic_api_key)


def embeddings_enabled() -> bool:
    settings = get_settings()
    if not settings.feature_embeddings:
        return False
    if settings.embedding_provider.strip().lower() == "openai":
        return bool(settings.openai_api_key)
    return False


@lru_cache(maxsize=1)
def _gateway_marker() -> str:
    settings = get_settings()
    return "|".join(
        [
            settings.llm_primary,
            settings.llm_fallback,
            settings.openai_base_url,
            "key" if settings.openai_api_key else "nokey",
        ]
    )


__all__ = [
    "LLMProvider",
    "LLMUnavailableError",
    "chat_model_for",
    "chat_provider",
    "embedding_provider",
    "embeddings_enabled",
    "llm_enabled",
]
