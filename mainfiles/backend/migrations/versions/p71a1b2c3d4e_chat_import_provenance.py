"""Phase 7 P7-1: foreign chat import provenance on chats.

Revision ID: p71a1b2c3d4e
Revises: f5c0a1b2c3d4
Create Date: 2026-12-12

Column adds (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``):

- ``chats.import_source`` — nullable internal format id of the export
  a chat was imported from; NULL for chats created in Sangam.
- ``chats.import_fingerprint`` — nullable content hash used to
  deduplicate re-imports for the same owner, with index
  ``ix_chats_import_fingerprint`` matching the model's ``index=True``.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'p71a1b2c3d4e'
down_revision: str | Sequence[str] | None = 'f5c0a1b2c3d4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('chats', sa.Column('import_source', sa.String(32), nullable=True))
    op.add_column(
        'chats', sa.Column('import_fingerprint', sa.String(64), nullable=True))
    op.create_index(
        'ix_chats_import_fingerprint', 'chats', ['import_fingerprint'])


def downgrade() -> None:
    op.drop_index('ix_chats_import_fingerprint', table_name='chats')
    op.drop_column('chats', 'import_fingerprint')
    op.drop_column('chats', 'import_source')
