"""add feature_flags table with RLS (F-ADM-05)

Revision ID: phase2_017
Revises: phase2_016
Create Date: 2026-12-19

Environment-scoped feature-flag overrides. The table is deployment-global
configuration (no user-owned rows), so the RLS policy permits reads from
any app session (including background workers) while writes require an
authenticated app session; admin-only writes are additionally enforced by
``require_admin`` in the API layer. Missing rows fall back to env settings.
"""

from typing import Sequence, Union

from alembic import op
from app.db.models import Base, FeatureFlag

revision: str = "phase2_017"
down_revision: Union[str, None] = "phase2_016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SETTING = "nullif(current_setting('app.user_id', true), '')"


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), tables=[FeatureFlag.__table__])
    op.execute("ALTER TABLE feature_flags ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY feature_flags_read_access ON feature_flags "
        "FOR SELECT USING (true)"
    )
    for action, clause in (
        ("INSERT", f"WITH CHECK ({_SETTING} IS NOT NULL)"),
        ("UPDATE", f"USING ({_SETTING} IS NOT NULL) WITH CHECK ({_SETTING} IS NOT NULL)"),
        ("DELETE", f"USING ({_SETTING} IS NOT NULL)"),
    ):
        op.execute(
            f"CREATE POLICY feature_flags_{action.lower()}_access ON feature_flags "
            f"FOR {action} {clause}"
        )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON feature_flags TO myjobportal_app")


def downgrade() -> None:
    op.execute("REVOKE ALL ON feature_flags FROM myjobportal_app")
    for suffix in ("read", "insert", "update", "delete"):
        op.execute(
            f"DROP POLICY IF EXISTS feature_flags_{suffix}_access ON feature_flags"
        )
    op.execute("ALTER TABLE feature_flags DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TABLE IF EXISTS feature_flags")
