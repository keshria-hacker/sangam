"""Phase 3 batch P3-28 provider-role-defaults table.

Revision ID: 249ad16e97c4
Revises: 96c79842448d
Create Date: 2026-12-10

New table (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-28 worker created this table via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The model lives in ``backend/models.py``
(``ProviderRoleDefault``) — moved there from
``backend/api_routes/providers_routes.py`` in the Phase 3 close-out
re-baseline (SG-0131 layering guard):

- ``provider_role_defaults`` — one row per (provider, account)
  holding the auto-assigned language/embedding model ids for that
  provider, written only by a successful auto-assign (test first,
  assign second).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '249ad16e97c4'
down_revision: str | Sequence[str] | None = '96c79842448d'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'provider_role_defaults',
        sa.Column('provider_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.String(length=64), nullable=False),
        sa.Column('language_model', sa.String(length=200), nullable=True),
        sa.Column('embedding_model', sa.String(length=200), nullable=True),
        sa.Column('embedding_source', sa.String(length=16), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('provider_id', 'user_id'),
    )


def downgrade() -> None:
    op.drop_table('provider_role_defaults')
