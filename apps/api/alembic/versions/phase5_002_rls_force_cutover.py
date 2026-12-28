"""RLS FORCE cutover groundwork: LOGIN-capable app role + FORCE RLS

Revision ID: phase5_002
Revises: phase5_001
Create Date: 2026-12-28

Makes ``myjobportal_app`` LOGIN-capable (password must be set by ops via
ALTER ROLE ... PASSWORD before connecting) and FORCEs row-level security
on every user-scoped table so even the table owner is subject to policies.
Pairs with ``DATABASE_URL_APP`` + ``RLS_FORCE=true`` in settings. The
policies themselves landed in phase2_010/phase4_001; this migration only
forces enforcement. Downgrade removes FORCE (policies remain enabled).
"""

from typing import Sequence, Union

from alembic import op

revision: str = "phase5_002"
down_revision: Union[str, None] = "phase5_001"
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
    "notification_preferences",
    "agent_clarifications",
    "billing_subscriptions",
    "billing_quota_usage",
    "billing_invoices",
    "user_quota_overrides",
    "break_glass_grants",
]

_CHILD_TABLES = ["application_events", "agent_steps"]


def upgrade() -> None:
    op.execute("ALTER ROLE myjobportal_app LOGIN")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public "
        "TO myjobportal_app"
    )
    for table in [*_USER_TABLES, *_CHILD_TABLES]:
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in [*_USER_TABLES, *_CHILD_TABLES]:
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER ROLE myjobportal_app NOLOGIN")
