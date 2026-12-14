"""add saved_search_alerts

Revision ID: phase2_009
Revises: phase2_008
Create Date: 2026-12-14

"""

from typing import Sequence, Union

from alembic import op
from app.db.models import Base, SavedSearchAlert

revision: str = "phase2_009"
down_revision: Union[str, None] = "phase2_008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[SavedSearchAlert.__table__],
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS saved_search_alerts")
