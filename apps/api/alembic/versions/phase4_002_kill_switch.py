"""add killed application status and killed_at (F-ADM-04 / F-BATCH-05)

Revision ID: phase4_002
Revises: phase4_001
Create Date: 2026-12-21

The kill switch is a terminal application state: it stops scheduled
followups and blocks unattended apply preflight. ``killed_at`` was left on
the ORM by an earlier reverted attempt; this migration creates the column
and the matching enum value that attempt never shipped.
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "phase4_002"
down_revision: Union[str, None] = "phase4_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # SQLAlchemy derives the native enum type name from the AppStatus class.
    op.execute("ALTER TYPE appstatus ADD VALUE IF NOT EXISTS 'killed'")
    op.add_column(
        "applications", sa.Column("killed_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    # Postgres cannot remove a single enum value safely; leaving `killed`
    # declared is harmless. Drop the column so the ORM and schema agree.
    op.drop_column("applications", "killed_at")
