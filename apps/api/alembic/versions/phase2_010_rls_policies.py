"""enable RLS user-isolation policies + app role (F-MEM-05)

Revision ID: phase2_010
Revises: phase2_009
Create Date: 2026-12-14

Policies are enabled (not FORCEd) in this step: the connecting role still
owns the tables and therefore bypasses RLS today, so runtime behavior is
unchanged while every user-scoped table gains its policy and the
non-owner ``myjobportal_app`` role receives grants. The deployment
follow-up is to connect as ``myjobportal_app`` (or FORCE ROW LEVEL
SECURITY) once worker paths all set ``app.user_id``; the session layer
already maintains that setting (see app/db/session.py ScopedAsyncSession).
Until then enforcement proof is via SET ROLE in tests/scripts.

"""

from typing import Sequence, Union

from alembic import op

revision: str = "phase2_010"
down_revision: Union[str, None] = "phase2_009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_USER_TABLES = [
    "user_profiles",
    "auth_tokens",
    "auth_refresh_tokens",
    "resumes",
    "matches",
    "generations",
    "applications",
    "notifications",
    "saved_searches",
    "saved_search_alerts",
    "user_facts",
    "memory_events",
    "application_answers",
    "agent_runs",
    "batches",
    "batch_items",
    "portal_accounts",
    "apply_attempts",
    "consents",
    "task_runs",
    "preference_signals",
    "learned_preference_profiles",
]

_NULLABLE_USER_TABLES = {"task_runs", "agent_runs"}

_SETTING = "nullif(current_setting('app.user_id', true), '')::uuid"


def _policy_expr(table: str) -> str:
    if table in _NULLABLE_USER_TABLES:
        return f"(user_id IS NULL OR user_id = {_SETTING})"
    return f"(user_id = {_SETTING})"


def upgrade() -> None:
    for table in _USER_TABLES:
        expr = _policy_expr(table)
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_user_isolation ON {table} "
            f"USING {expr} WITH CHECK {expr}"
        )

    # Child tables without user_id: scope through their parent row.
    op.execute("ALTER TABLE application_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY application_events_user_isolation ON application_events "
        f"USING (EXISTS (SELECT 1 FROM applications a WHERE a.id = application_events.application_id AND a.user_id = {_SETTING})) "
        f"WITH CHECK (EXISTS (SELECT 1 FROM applications a WHERE a.id = application_events.application_id AND a.user_id = {_SETTING}))"
    )
    op.execute("ALTER TABLE agent_steps ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY agent_steps_user_isolation ON agent_steps "
        f"USING (EXISTS (SELECT 1 FROM agent_runs r WHERE r.id = agent_steps.run_id AND (r.user_id IS NULL OR r.user_id = {_SETTING}))) "
        f"WITH CHECK (EXISTS (SELECT 1 FROM agent_runs r WHERE r.id = agent_steps.run_id AND (r.user_id IS NULL OR r.user_id = {_SETTING})))"
    )

    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'myjobportal_app') THEN "
        "CREATE ROLE myjobportal_app NOLOGIN; "
        "END IF; END $$"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO myjobportal_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO myjobportal_app")


def downgrade() -> None:
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM myjobportal_app")
    op.execute("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM myjobportal_app")
    op.execute("DROP ROLE IF EXISTS myjobportal_app")
    for table in ["application_events", "agent_steps", *_USER_TABLES]:
        op.execute(f"DROP POLICY IF EXISTS {table}_user_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
