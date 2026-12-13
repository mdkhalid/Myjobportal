"""add unique constraint on matches(user_id, job_id)

Revision ID: phase1_002
Revises: phase1_001
Create Date: 2026-12-13

"""

from typing import Sequence, Union

from alembic import op

revision: str = "phase1_002"
down_revision: Union[str, None] = "phase1_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "DELETE FROM matches a USING matches b "
        "WHERE a.id < b.id AND a.user_id = b.user_id AND a.job_id = b.job_id"
    )
    op.execute(
        "ALTER TABLE matches ADD CONSTRAINT uq_matches_user_job "
        "UNIQUE (user_id, job_id)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE matches DROP CONSTRAINT uq_matches_user_job")
