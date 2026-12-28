"""Embedding helpers shared by resumes, jobs, and the answer bank.

Failures raise ``LLMUnavailableError`` to callers that must handle them, or
are swallowed here (``embed_or_none``) for best-effort paths. Content-hash
reuse avoids re-embedding unchanged text.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from typing import Any

from app.core.config import get_settings
from app.integrations.llm import LLMUnavailableError, embedding_provider, embeddings_enabled
from app.modules.resumes.parser import resume_to_text

logger = logging.getLogger(__name__)

BATCH_SIZE = 32


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def job_text(title: str | None, description: str | None) -> str:
    return " ".join(part for part in (title or "", description or "") if part).strip()


async def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    """Embed texts in batches. Raises LLMUnavailableError if unconfigured."""
    settings = get_settings()
    provider = embedding_provider()
    vectors: list[list[float]] = []
    for start in range(0, len(texts), BATCH_SIZE):
        batch = [text for text in texts[start : start + BATCH_SIZE]]
        vectors.extend(await provider.embed(batch, model=settings.embedding_model))
    return vectors


async def embed_or_none(text: str) -> list[float] | None:
    if not text.strip() or not embeddings_enabled():
        return None
    try:
        vectors = await embed_texts([text])
        return vectors[0] if vectors else None
    except LLMUnavailableError as exc:
        logger.info("Embedding unavailable, continuing without vectors: %s", exc)
        return None


async def embed_resume_text(parsed: dict[str, Any]) -> list[float] | None:
    return await embed_or_none(resume_to_text(parsed))
