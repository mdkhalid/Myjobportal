"""add agent audit trail (agent_runs, agent_steps)

Revision ID: phase2_003
Revises: phase2_002
Create Date: 2026-12-14

"""

from typing import Sequence, Union

from alembic import op
from app.db.models import AgentRun, AgentStep, Base

revision: str = "phase2_003"
down_revision: Union[str, None] = "phase2_002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[AgentRun.__table__, AgentStep.__table__],
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS agent_steps")
    op.execute("DROP TABLE IF EXISTS agent_runs")
