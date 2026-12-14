"""add preference learning (preference_signals, learned_preference_profiles)

Revision ID: phase2_007
Revises: phase2_006
Create Date: 2026-12-14

"""

from typing import Sequence, Union

from alembic import op
from app.db.models import Base, LearnedPreferenceProfile, PreferenceSignal

revision: str = "phase2_007"
down_revision: Union[str, None] = "phase2_006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[LearnedPreferenceProfile.__table__, PreferenceSignal.__table__],
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS preference_signals")
    op.execute("DROP TABLE IF EXISTS learned_preference_profiles")
