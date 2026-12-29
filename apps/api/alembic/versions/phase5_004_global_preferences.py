"""add global_preference_aggregates (de-identified, no RLS/user_id)

Revision ID: phase5_004
Revises: phase5_003
Create Date: 2026-12-29

De-identified scalar-dimension preference aggregates for F-MEM-03. No
user_id column by design: rows are k-anonymity thresholded in code and
readable by any app session (admin reads are role-gated in the API layer).
"""

from typing import Sequence, Union

from alembic import op
from app.db.models import Base, GlobalPreferenceAggregate

revision: str = "phase5_004"
down_revision: Union[str, None] = "phase5_003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[GlobalPreferenceAggregate.__table__],
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON global_preference_aggregates "
        "TO myjobportal_app"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS global_preference_aggregates")
