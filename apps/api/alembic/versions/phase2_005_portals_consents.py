"""add portal adapters, portal accounts, and consents

Revision ID: phase2_005
Revises: phase2_004
Create Date: 2026-12-14

"""

from typing import Sequence, Union

from alembic import op
from app.db.models import Base, Consent, PortalAccount, PortalAdapter

revision: str = "phase2_005"
down_revision: Union[str, None] = "phase2_004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[PortalAdapter.__table__, PortalAccount.__table__, Consent.__table__],
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS consents")
    op.execute("DROP TABLE IF EXISTS portal_accounts")
    op.execute("DROP TABLE IF EXISTS portal_adapters")
    op.execute("DROP TYPE IF EXISTS consent_scope")
