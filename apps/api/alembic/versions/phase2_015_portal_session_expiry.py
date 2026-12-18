"""add portal account session expiry (F-PORT-06)

Revision ID: phase2_015
Revises: phase2_014
Create Date: 2026-12-18

Tracks session-material expiry so the purge job can remove expired vault
records without decrypting them. Revocation clears the column and refs.
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "phase2_015"
down_revision: Union[str, None] = "phase2_014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "portal_accounts",
        sa.Column("session_expires_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("portal_accounts", "session_expires_at")
