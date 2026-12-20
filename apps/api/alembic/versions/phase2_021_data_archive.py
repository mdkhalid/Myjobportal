"""add archive schema and minimal-data archive tables (F-PHASE3-07)

Revision ID: phase2_021
Revises: phase2_020

Archive-first lifecycle for rows that age out of the live tables. Only the
fields needed for reporting, user lookup and compliance are retained; large
payloads (generated documents, embeddings, full agent traces) stay in the
live tables or object storage until deleted. Archived user tables carry the
same ``app.user_id`` RLS policy as their live counterparts, and every move
is recorded in ``archive.operations`` for audit/compliance review.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "phase2_021"
down_revision: Union[str, None] = "phase2_020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SETTING = "nullif(current_setting('app.user_id', true), '')::uuid"

_USER_TABLES = ("matches", "generations", "task_runs", "batch_items")
_NULLABLE_USER_TABLES = {"task_runs"}

_CREATE_SQL = (
    """
    CREATE TABLE IF NOT EXISTS archive.matches (
        id uuid PRIMARY KEY,
        user_id uuid NOT NULL,
        job_id uuid NOT NULL,
        resume_id uuid,
        score double precision NOT NULL,
        status text NOT NULL,
        rationale jsonb,
        missing_skills jsonb NOT NULL DEFAULT '[]'::jsonb,
        model_version text,
        created_at timestamptz NOT NULL,
        archived_at timestamptz NOT NULL DEFAULT now(),
        retain_until timestamptz NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS archive.generations (
        id uuid PRIMARY KEY,
        user_id uuid NOT NULL,
        job_id uuid NOT NULL,
        type text NOT NULL,
        status text NOT NULL,
        prompt_version text NOT NULL,
        model text,
        provider text,
        tokens_in integer,
        tokens_out integer,
        cost_usd double precision,
        error text,
        created_at timestamptz NOT NULL,
        completed_at timestamptz,
        archived_at timestamptz NOT NULL DEFAULT now(),
        retain_until timestamptz NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS archive.task_runs (
        id uuid PRIMARY KEY,
        task_name text NOT NULL,
        queue text NOT NULL,
        status text NOT NULL,
        error text,
        user_id uuid,
        correlation_id text NOT NULL,
        started_at timestamptz,
        finished_at timestamptz,
        created_at timestamptz NOT NULL,
        archived_at timestamptz NOT NULL DEFAULT now(),
        retain_until timestamptz NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS archive.batch_items (
        id uuid PRIMARY KEY,
        batch_id uuid NOT NULL,
        user_id uuid NOT NULL,
        job_id uuid NOT NULL,
        generation_id uuid,
        application_id uuid,
        stage text NOT NULL,
        message text,
        attempts integer NOT NULL,
        error text,
        position integer NOT NULL,
        started_at timestamptz,
        finished_at timestamptz,
        created_at timestamptz NOT NULL,
        archived_at timestamptz NOT NULL DEFAULT now(),
        retain_until timestamptz NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS archive.operations (
        operation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        table_name text NOT NULL,
        archived_before timestamptz NOT NULL,
        delete_live boolean NOT NULL DEFAULT false,
        row_count integer NOT NULL DEFAULT 0,
        deleted_count integer NOT NULL DEFAULT 0,
        started_at timestamptz NOT NULL DEFAULT now(),
        finished_at timestamptz,
        status text NOT NULL DEFAULT 'running',
        details jsonb NOT NULL DEFAULT '{}'::jsonb
    )
    """,
)

_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS ix_archive_matches_user_created "
    "ON archive.matches (user_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_archive_generations_user_created "
    "ON archive.generations (user_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_archive_task_runs_created "
    "ON archive.task_runs (created_at)",
    "CREATE INDEX IF NOT EXISTS ix_archive_batch_items_batch_created "
    "ON archive.batch_items (batch_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_archive_operations_started_at "
    "ON archive.operations (started_at DESC)",
)


def _policy_expr(table: str) -> str:
    if table in _NULLABLE_USER_TABLES:
        return f"(user_id IS NULL OR user_id = {_SETTING})"
    return f"user_id = {_SETTING}"


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS archive")
    for statement in _CREATE_SQL:
        op.execute(statement)
    for statement in _INDEX_SQL:
        op.execute(statement)

    for table in _USER_TABLES:
        expr = _policy_expr(table)
        op.execute(f"ALTER TABLE archive.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS archive_{table}_user_isolation ON archive.{table}")
        op.execute(
            f"CREATE POLICY archive_{table}_user_isolation ON archive.{table} "
            f"USING ({expr}) WITH CHECK ({expr})"
        )

    op.execute("GRANT USAGE ON SCHEMA archive TO myjobportal_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
        "IN SCHEMA archive TO myjobportal_app"
    )


def downgrade() -> None:
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA archive FROM myjobportal_app")
    op.execute("REVOKE USAGE ON SCHEMA archive FROM myjobportal_app")
    for table in _USER_TABLES:
        op.execute(f"DROP POLICY IF EXISTS archive_{table}_user_isolation ON archive.{table}")
        op.execute(f"ALTER TABLE archive.{table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP SCHEMA IF EXISTS archive CASCADE")
