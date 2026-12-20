"""archive-first lifecycle marker for generations (F-PHASE3-02)

Revision ID: phase2_019
Revises: phase2_018

The original partition DDL attempted to turn the existing ``generations``
table into a declarative partitioned table with invalid trigger SQL. It is
superseded by the archive-first lifecycle in ``phase2_021``: old rows are
copied into ``archive.generations`` with only the fields needed for
reporting/compliance and then optionally removed from the live table.
Declarative partitioning requires dropping/recreating FKs from
``applications`` and ``batch_items`` and is deferred.
"""

from typing import Sequence, Union

revision: str = "phase2_019"
down_revision: Union[str, None] = "phase2_018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """No schema changes: superseded by the archive-first lifecycle."""
    return None


def downgrade() -> None:
    """No schema changes to reverse."""
    return None
