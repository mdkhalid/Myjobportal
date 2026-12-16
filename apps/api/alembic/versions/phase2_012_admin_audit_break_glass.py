"""add audit_logs + break_glass_grants with RLS (F-ADM-07)

Revision ID: phase2_012
Revises: phase2_011
Create Date: 2026-12-16

Admin audit trail (append-only for the app role: SELECT/INSERT grants only)
and time-limited break-glass grants for reading one user's memory content.
RLS policies ship with the tables (guardrail): enabled not FORCEd, scoped
by actor/admin id via ``app.user_id`` like phase2_010/011. The connecting
owner bypasses until the app-role deployment cutover; cross-admin reads
then need the documented privileged route.
"""

from typing import Sequence, Union

from alembic import op
from app.db.models import AuditLog, Base, BreakGlassGrant

revision: str = "phase2_012"
down_revision: Union[str, None] = "phase2_011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SETTING = "nullif(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(), tables=[AuditLog.__table__, BreakGlassGrant.__table__]
    )

    op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY audit_logs_actor_isolation ON audit_logs "
        f"USING (actor_id IS NULL OR actor_id = {_SETTING}) "
        f"WITH CHECK (actor_id IS NULL OR actor_id = {_SETTING})"
    )
    # Append-only for the application role: no UPDATE/DELETE grants.
    op.execute("GRANT SELECT, INSERT ON audit_logs TO myjobportal_app")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE audit_logs_id_seq TO myjobportal_app")

    op.execute("ALTER TABLE break_glass_grants ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY break_glass_grants_admin_isolation ON break_glass_grants "
        f"USING (admin_id = {_SETTING}) WITH CHECK (admin_id = {_SETTING})"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON break_glass_grants TO myjobportal_app"
    )


def downgrade() -> None:
    op.execute("REVOKE SELECT, INSERT, UPDATE ON break_glass_grants FROM myjobportal_app")
    op.execute("DROP POLICY IF EXISTS break_glass_grants_admin_isolation ON break_glass_grants")
    op.execute("ALTER TABLE break_glass_grants DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TABLE IF EXISTS break_glass_grants")

    op.execute("REVOKE USAGE, SELECT ON SEQUENCE audit_logs_id_seq FROM myjobportal_app")
    op.execute("REVOKE SELECT, INSERT ON audit_logs FROM myjobportal_app")
    op.execute("DROP POLICY IF EXISTS audit_logs_actor_isolation ON audit_logs")
    op.execute("ALTER TABLE audit_logs DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TABLE IF EXISTS audit_logs")
