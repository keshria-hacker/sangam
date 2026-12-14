"""Phase 4 batch P4-B2: scope diagram brands per account (P2-6, D-P4-B2-2).

Revision ID: eb984e7e7884
Revises: 9f3a7c2e1b84
Create Date: 2026-12-11

Column add (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``):

- ``diagram_brands.user_id`` — nullable on purpose. Brands created
  before scoping have no owner and stay legacy-readable (the
  single-owner-legacy precedent: no guessed owners, no bulk
  backfill); every brand created now is stamped with its owner.
  SQLite cannot add a NOT NULL column without a default, and a
  default here would invent an owner — so the column is nullable
  with no server default, matching the model's
  ``Mapped[str | None]``.
- Index ``ix_diagram_brands_user_id`` matches the model's
  ``index=True`` (SQLAlchemy's default ``ix_<table>_<column>`` name).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'eb984e7e7884'
down_revision: str | Sequence[str] | None = '9f3a7c2e1b84'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'diagram_brands',
        sa.Column('user_id', sa.String(64), nullable=True),
    )
    op.create_index('ix_diagram_brands_user_id', 'diagram_brands', ['user_id'])


def downgrade() -> None:
    op.drop_index('ix_diagram_brands_user_id', table_name='diagram_brands')
    op.drop_column('diagram_brands', 'user_id')
