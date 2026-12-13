"""add application answer bank (application_answers)

Revision ID: phase2_002
Revises: phase2_001
Create Date: 2026-12-14

"""

from typing import Sequence, Union

from alembic import op
from app.db.models import ApplicationAnswer, Base

revision: str = "phase2_002"
down_revision: Union[str, None] = "phase2_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[ApplicationAnswer.__table__],
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS application_answers")
