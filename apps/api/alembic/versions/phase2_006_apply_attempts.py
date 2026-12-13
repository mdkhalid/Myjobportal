"""add apply_attempts

Revision ID: phase2_006
Revises: phase2_005
Create Date: 2026-12-14

"""

from typing import Sequence, Union

from alembic import op
from app.db.models import ApplyAttempt, Base

revision: str = "phase2_006"
down_revision: Union[str, None] = "phase2_005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[ApplyAttempt.__table__],
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS apply_attempts")
