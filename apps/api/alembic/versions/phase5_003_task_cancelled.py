"""add TaskStatus.cancelled enum value

Revision ID: phase5_003
Revises: phase5_002
Create Date: 2026-12-29

Matching debounce supersedes queued/running tasks as 'cancelled'; the enum
member was missing (runtime AttributeError path + mypy failure). Postgres
enum values cannot be removed, so downgrade is a no-op for the type.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "phase5_003"
down_revision: Union[str, None] = "phase5_002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TYPE taskstatus ADD VALUE IF NOT EXISTS 'cancelled'")


def downgrade() -> None:
    # Postgres cannot drop enum values; leaving 'cancelled' in place is safe.
    pass
