"""add user_quota_overrides with RLS (F-GEN-08/F-ADM-03)

Revision ID: phase2_011
Revises: phase2_010
Create Date: 2026-12-15

Per-user quota overrides ship with their RLS policy (guardrail: RLS
policies ship with the table). As with phase2_010, policies are enabled
not FORCEd and the connecting owner bypasses them; the non-owner
``myjobportal_app`` role is granted access. Admin-wide usage reads and
cross-user override writes are authorized by ``require_admin`` at the
application layer while the owner connection is used. When the deployment
switches to the app role, those cross-user admin paths need a
privileged/SECURITY DEFINER route (documented follow-up in phase2_010).
"""

from typing import Sequence, Union

from alembic import op
from app.db.models import Base, UserQuotaOverride

revision: str = "phase2_011"
down_revision: Union[str, None] = "phase2_010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SETTING = "nullif(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), tables=[UserQuotaOverride.__table__])
    op.execute("ALTER TABLE user_quota_overrides ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY user_quota_overrides_user_isolation ON user_quota_overrides "
        f"USING (user_id = {_SETTING}) WITH CHECK (user_id = {_SETTING})"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON user_quota_overrides TO myjobportal_app"
    )


def downgrade() -> None:
    op.execute("REVOKE ALL ON user_quota_overrides FROM myjobportal_app")
    op.execute(
        "DROP POLICY IF EXISTS user_quota_overrides_user_isolation ON user_quota_overrides"
    )
    op.execute("ALTER TABLE user_quota_overrides DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TABLE IF EXISTS user_quota_overrides")
