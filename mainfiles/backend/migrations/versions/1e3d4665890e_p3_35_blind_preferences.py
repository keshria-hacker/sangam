"""Phase 3 batch P3-35 blind-preferences table.

Revision ID: 1e3d4665890e
Revises: f8e251db9b43
Create Date: 2026-12-10

New table (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-35 worker created this table via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The model lives in ``backend/models.py``
(``BlindPreference``):

- ``blind_preferences`` — one row per blind pairwise pick: which
  model won a blind comparison run (winner/loser are the REAL model
  ids, resolved server-side from the blind run's letter mapping at
  vote time). Kept apart from ``ArenaResult`` on purpose (D-P335-7):
  a blind pick is a per-account routing preference signal, and
  mixing the two would pollute both leaderboards.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '1e3d4665890e'
down_revision: str | Sequence[str] | None = 'f8e251db9b43'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'blind_preferences',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.String(length=12),
                  sa.ForeignKey('users.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('prompt', sa.String(length=500), nullable=False),
        sa.Column('winner_model', sa.String(length=200), nullable=False),
        sa.Column('loser_model', sa.String(length=200), nullable=False),
        sa.Column('models_compared', sa.String(length=500), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_blind_preferences_user_id', 'blind_preferences', ['user_id'])


def downgrade() -> None:
    op.drop_index(
        'ix_blind_preferences_user_id', table_name='blind_preferences')
    op.drop_table('blind_preferences')
