from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any


class VectorStore(ABC):
    """pgvector-backed similarity search behind an interface (LLD §hybrid).

    Every router method takes an explicit ``user_id``: per-user namespaces
    are enforced in SQL (AGENT.md §6), never by caller discipline alone.
    """

    @abstractmethod
    async def similar_jobs(
        self, *, embedding: Sequence[float], limit: int = 100
    ) -> list[dict[str, Any]]:
        """Return jobs nearest to the embedding: [{job_id, distance}]."""
        raise NotImplementedError

    @abstractmethod
    async def similar_answers(
        self, *, user_id: str, embedding: Sequence[float], limit: int = 20
    ) -> list[dict[str, Any]]:
        """Return the user's answers nearest to the embedding."""
        raise NotImplementedError


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """Pure cosine similarity for fusion math and tests (no DB)."""
    if len(left) != len(right) or not left:
        return 0.0
    dot: float = sum(float(a) * float(b) for a, b in zip(left, right, strict=True))
    left_norm: float = sum(float(a) * float(a) for a in left) ** 0.5
    right_norm: float = sum(float(b) * float(b) for b in right) ** 0.5
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return float(dot / (left_norm * right_norm))


def fuse_scores(
    *,
    deterministic: dict[str, float],
    vector_similarity: dict[str, float],
    vector_weight: float,
) -> dict[str, float]:
    """Blend deterministic scores (0-100) with vector similarity (-1..1).

    Vector similarity maps to 0-100 via max(0, sim)*100. The blended score
    stays in [deterministic - weight*100, deterministic + weight*100] scaled
    convexly: (1-w)*det + w*vec. Pure; used by matching and agent scoring.
    """
    weight = max(0.0, min(1.0, float(vector_weight)))
    blended: dict[str, float] = {}
    for job_id, det_score in deterministic.items():
        vec_score = max(0.0, min(1.0, float(vector_similarity.get(job_id, 0.0)))) * 100.0
        blended[job_id] = round((1.0 - weight) * float(det_score) + weight * vec_score, 2)
    return blended
