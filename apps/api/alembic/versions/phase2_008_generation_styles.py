"""add generations.style for resume styles/templates

Revision ID: phase2_008
Revises: phase2_007
Create Date: 2026-12-14

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "phase2_008"
down_revision: Union[str, None] = "phase2_007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "generations",
        sa.Column("style", sa.String(32), nullable=False, server_default="classic"),
    )


def downgrade() -> None:
    op.drop_column("generations", "style")
