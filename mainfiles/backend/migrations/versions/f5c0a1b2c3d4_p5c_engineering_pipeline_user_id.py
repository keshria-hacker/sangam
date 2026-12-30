"""Phase 5 P5-C: scope engineering pipelines per account.

Revision ID: f5c0a1b2c3d4
Revises: e76a1b2c3d4f
Create Date: 2026-12-11

Column add (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``), following the P4-B2 diagram-brand
precedent:

- ``engineering_pipelines.user_id`` — nullable on purpose. Pipelines
  created before scoping have no owner and stay legacy-readable (the
  single-owner-legacy precedent: no guessed owners, no bulk
  backfill); every pipeline created now is stamped with its owner.
- Index ``ix_engineering_pipelines_user_id`` matches the model's
  ``index=True`` (SQLAlchemy's default ``ix_<table>_<column>`` name).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'f5c0a1b2c3d4'
down_revision: str | Sequence[str] | None = 'e76a1b2c3d4f'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'engineering_pipelines',
        sa.Column('user_id', sa.String(64), nullable=True),
    )
    op.create_index(
        'ix_engineering_pipelines_user_id', 'engineering_pipelines', ['user_id'])


def downgrade() -> None:
    op.drop_index(
        'ix_engineering_pipelines_user_id', table_name='engineering_pipelines')
    op.drop_column('engineering_pipelines', 'user_id')
