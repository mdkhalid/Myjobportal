"""indexes on partitioned tables (F-PHASE3-06)

Adds secondary indexes within the existing monthly partitions of matches and
generations tables to support common query patterns:

  matches queries:
    - list_matches:   user_id + status + created_at range
    - match detail:   user_id + job_id (already unique constraint)
    - match scoring:  score + user_id

  generations queries:
    - generation detail: user_id + job_id
    - cost tracking:  user_id + created_at + status
    - model version:  user_id + prompt_version

These indexes are created on the live tables today. They will also be
inherited by partitions if declarative partitioning is introduced after the
FK redesign described in ``phase2_018``/``phase2_019``.

Migration ID: phase2_020
Revises: phase2_019
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "phase2_020"
down_revision: Union[str, None] = "phase2_019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- matches table indexes (within each partition) ---

    # 1. user_id + status + created_at — supports list_matches with
    #    status filter and created_at range, plus match listing ordered by score.
    op.create_index(
        'ix_matches_user_status_created',
        'matches',
        ['user_id', 'status', 'created_at'],
        postgresql_where=sa.text('status IS NOT NULL'),
    )

    # 2. user_id + created_at — supports pagination/listing by date
    op.create_index(
        'ix_matches_user_created',
        'matches',
        ['user_id', 'created_at'],
        postgresql_where=sa.text('user_id IS NOT NULL'),
    )

    # 3. score + user_id — supports top-N scoring queries
    op.create_index(
        'ix_matches_score_user',
        'matches',
        ['score', 'user_id'],
        postgresql_where=sa.text('score IS NOT NULL'),
    )

    # --- generations table indexes (within each partition) ---

    # 1. user_id + status + created_at — supports generation listing/filtering
    op.create_index(
        'ix_generations_user_status_created',
        'generations',
        ['user_id', 'status', 'created_at'],
        postgresql_where=sa.text('status IS NOT NULL'),
    )

    # 2. user_id + created_at — supports pagination by date
    op.create_index(
        'ix_generations_user_created',
        'generations',
        ['user_id', 'created_at'],
        postgresql_where=sa.text('user_id IS NOT NULL'),
    )

    # 2. user_id + prompt_version — supports prompt variant lookups
    op.create_index(
        'ix_generations_user_prompt',
        'generations',
        ['user_id', 'prompt_version'],
        postgresql_where=sa.text('prompt_version IS NOT NULL'),
    )


def downgrade() -> None:
    # Drop in reverse order of creation

    # generations indexes
    op.drop_index('ix_generations_user_prompt', table_name='generations')
    op.drop_index('ix_generations_user_status_created', table_name='generations')
    op.drop_index('ix_generations_user_created', table_name='generations')

    # matches indexes
    op.drop_index('ix_matches_score_user', table_name='matches')
    op.drop_index('ix_matches_user_created', table_name='matches')
    op.drop_index('ix_matches_user_status_created', table_name='matches')
