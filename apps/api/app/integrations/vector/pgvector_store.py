"""pgvector similarity queries (ANN cosine via HNSW/CTE).

Jobs are global (no user scoping); answers are always filtered by
``user_id`` in SQL. Distances use the ``<=>`` cosine-distance operator;
similarity = 1 - distance.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.vector.base import VectorStore


def _literal(embedding: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(value)) for value in embedding) + "]"


class PgVectorStore(VectorStore):
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def similar_jobs(
        self, *, embedding: Sequence[float], limit: int = 100
    ) -> list[dict[str, Any]]:
        if not embedding:
            return []
        rows = (
            await self._db.execute(
                text(
                    """
                    SELECT id::text AS job_id,
                           1.0 - (embedding <=> CAST(:vec AS vector)) AS similarity
                    FROM jobs
                    WHERE embedding IS NOT NULL AND status = 'active'
                    ORDER BY embedding <=> CAST(:vec AS vector)
                    LIMIT :limit
                    """
                ),
                {"vec": _literal(embedding), "limit": max(1, min(limit, 500))},
            )
        ).all()
        return [
            {"job_id": str(row.job_id), "similarity": float(row.similarity)} for row in rows
        ]

    async def similar_answers(
        self, *, user_id: str, embedding: Sequence[float], limit: int = 20
    ) -> list[dict[str, Any]]:
        if not embedding:
            return []
        rows = (
            await self._db.execute(
                text(
                    """
                    SELECT id::text AS answer_id,
                           1.0 - (embedding <=> CAST(:vec AS vector)) AS similarity
                    FROM application_answers
                    WHERE user_id = CAST(:user_id AS uuid)
                      AND embedding IS NOT NULL
                      AND confirmed_at IS NOT NULL
                      AND consent_to_reuse = true
                    ORDER BY embedding <=> CAST(:vec AS vector)
                    LIMIT :limit
                    """
                ),
                {
                    "vec": _literal(embedding),
                    "user_id": user_id,
                    "limit": max(1, min(limit, 200)),
                },
            )
        ).all()
        return [
            {"answer_id": str(row.answer_id), "similarity": float(row.similarity)}
            for row in rows
        ]


def get_vector_store(db: AsyncSession) -> VectorStore:
    return PgVectorStore(db)


__all__ = ["PgVectorStore", "get_vector_store"]
