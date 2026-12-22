"""add arena_results table

Revision ID: fa40fdcf16c8
Revises: c3d4e5f6a7b8
Create Date: 2026-10-09

Re-issued 2026-12-06 (stabilisation batch 1, D-STAB1-2): this file
previously claimed revision ``d4e5f6a7b8c9``, which was also claimed by
``d4e5f6a7b8c9_add_message_media_json.py`` — the duplicate broke
``alembic heads`` / ``alembic history``. The arena revision is now
``fa40fdcf16c8``; the media-json revision keeps ``d4e5f6a7b8c9``. The
re-issue is safe: no database ever recorded the old id (the only DB in
the repo has an empty ``alembic_version`` table and no code path ever
ran Alembic). Upgrade/downgrade content is unchanged.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'fa40fdcf16c8'
down_revision: str | Sequence[str] | None = 'c3d4e5f6a7b8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'arena_results',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True),
        sa.Column('prompt', sa.String(500), nullable=False),
        sa.Column('winner_model', sa.String(200), nullable=False),
        sa.Column('loser_model', sa.String(200), nullable=False),
        sa.Column('models_compared', sa.String(500), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('arena_results')
