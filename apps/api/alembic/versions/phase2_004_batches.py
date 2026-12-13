"""add batches and batch_items

Revision ID: phase2_004
Revises: phase2_003
Create Date: 2026-12-14

"""

from typing import Sequence, Union

from alembic import op
from app.db.models import Base, Batch, BatchItem

revision: str = "phase2_004"
down_revision: Union[str, None] = "phase2_003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[Batch.__table__, BatchItem.__table__],
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS batch_items")
    op.execute("DROP TABLE IF EXISTS batches")
    op.execute("DROP TYPE IF EXISTS apply_stage")
    op.execute("DROP TYPE IF EXISTS batch_status")
