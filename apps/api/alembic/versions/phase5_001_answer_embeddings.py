"""add HNSW index for application_answers embeddings

Revision ID: phase5_001
Revises: phase4_002
Create Date: 2026-12-28

"""

from typing import Sequence, Union

from alembic import op

revision: str = "phase5_001"
down_revision: Union[str, None] = "phase4_002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_application_answers_embedding_hnsw "
        "ON application_answers USING hnsw (embedding vector_cosine_ops) "
        "WHERE embedding IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_application_answers_embedding_hnsw")
