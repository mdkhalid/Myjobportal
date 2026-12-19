"""add auto_create_accounts consent scope (F-PORT-03)

Revision ID: phase2_016
Revises: phase2_015
Create Date: 2026-12-19

Per-portal consented account creation requires its own consent scope,
distinct from ``portal_account`` (which only allows connecting). Postgres
12+ permits adding an enum value inside the migration transaction; the
value is not used in this transaction.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "phase2_016"
down_revision: Union[str, None] = "phase2_015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # SQLAlchemy derives the native enum type name from the class name.
    op.execute("ALTER TYPE consentscope ADD VALUE IF NOT EXISTS 'auto_create_accounts'")


def downgrade() -> None:
    # Postgres cannot remove a single enum value safely; leaving it is
    # harmless because no other code path interprets it without consent.
    pass
