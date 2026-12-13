"""add verified fact store (user_facts, memory_events)

Revision ID: phase2_001
Revises: phase1_002
Create Date: 2026-12-14

"""

from typing import Sequence, Union

from alembic import op
from app.db.models import Base, MemoryEvent, UserFact

revision: str = "phase2_001"
down_revision: Union[str, None] = "phase1_002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[UserFact.__table__, MemoryEvent.__table__],
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS memory_events")
    op.execute("DROP TABLE IF EXISTS user_facts")
    op.execute("DROP TYPE IF EXISTS memory_source")
