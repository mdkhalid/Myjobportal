"""add agent clarification requests (F-AGT-04)

Revision ID: phase2_014
Revises: phase2_013
Create Date: 2026-12-18

Bounded clarification requests raised by the matching agent instead of
assuming missing or conflicting facts. RLS is enabled (not FORCEd) and
scoped to the owner via app.user_id, consistent with phase2_010+.
"""

from typing import Sequence, Union

from alembic import op
from app.db.models import AgentClarification, Base

revision: str = "phase2_014"
down_revision: Union[str, None] = "phase2_013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SETTING = "nullif(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), tables=[AgentClarification.__table__])

    op.execute("ALTER TABLE agent_clarifications ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY agent_clarifications_user_isolation ON agent_clarifications "
        f"USING (user_id = {_SETTING}) WITH CHECK (user_id = {_SETTING})"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON agent_clarifications TO myjobportal_app"
    )


def downgrade() -> None:
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON agent_clarifications FROM myjobportal_app"
    )
    op.execute(
        "DROP POLICY IF EXISTS agent_clarifications_user_isolation ON agent_clarifications"
    )
    op.execute("ALTER TABLE agent_clarifications DISABLE ROW LEVEL SECURITY")
    op.drop_table("agent_clarifications")
