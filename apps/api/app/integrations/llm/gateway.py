"""Provider-agnostic LLM gateway (LLD §10, HLD §LLM gateway).

Selection rules:
- Primary provider comes from ``LLM_PRIMARY`` (openai | anthropic), fallback
  from ``LLM_FALLBACK``. Anthropic chat lands behind the same surface later;
  until then it is skipped with a clear unconfigured error.
- Embeddings route to ``EMBEDDING_PROVIDER`` (openai today).
- Everything fails closed to ``LLMUnavailableError``; callers fall back to
  the deterministic path. ``llm_enabled`` / ``embeddings_enabled`` require a
  configured key, so keyless deployments behave exactly as before.
"""

from __future__ import annotations

from functools import lru_cache

from app.core.config import get_settings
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


def chat_provider() -> LLMProvider:
    """Return the configured primary chat provider or raise unavailable."""
    settings = get_settings()
    order = [name.strip().lower() for name in (settings.llm_primary, settings.llm_fallback)]
    for name in order:
        if name == "openai":
            provider = _openai_provider()
            if provider is not None:
                return provider
        elif name == "anthropic":
            if settings.anthropic_api_key:
                raise LLMUnavailableError(
                    "Anthropic chat provider is not wired yet; "
                    "set LLM_PRIMARY=openai or configure an OpenAI key."
                )
        elif name:
            raise LLMUnavailableError(f"Unknown LLM provider: {name}")
    raise LLMUnavailableError("No LLM provider configured (missing API key).")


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
    "chat_provider",
    "embedding_provider",
    "embeddings_enabled",
    "llm_enabled",
]
