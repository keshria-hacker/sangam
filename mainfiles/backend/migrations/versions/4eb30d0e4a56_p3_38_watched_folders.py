"""Phase 3 batch P3-38 watched-folder tables.

Revision ID: 4eb30d0e4a56
Revises: 1e3d4665890e
Create Date: 2026-12-10

New tables (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-38 worker created these tables via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The models live in ``backend/kb_sync.py``
(``WatchedFolder``, ``WatchedFile``):

- ``watched_folders`` — one watched folder source, owned by one
  account. The sync-status row lives here: last sync time plus the
  counts of the most recent sync (added / changed / removed /
  unchanged / skipped) and the last error string.
- ``watched_files`` — per-file sync state for one watched folder:
  the hash the last successful sync ingested, and the
  ``UploadedFile`` it produced. Composite primary key
  (``source_id``, ``rel_path``).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '4eb30d0e4a56'
down_revision: str | Sequence[str] | None = '1e3d4665890e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'watched_folders',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('path', sa.String(length=1024), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('last_synced_at', sa.DateTime(), nullable=True),
        sa.Column('last_added', sa.Integer(), nullable=False),
        sa.Column('last_changed', sa.Integer(), nullable=False),
        sa.Column('last_removed', sa.Integer(), nullable=False),
        sa.Column('last_unchanged', sa.Integer(), nullable=False),
        sa.Column('last_skipped', sa.Integer(), nullable=False),
        sa.Column('files_seen', sa.Integer(), nullable=False),
        sa.Column('last_error', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_watched_folders_user_id', 'watched_folders', ['user_id'])
    op.create_table(
        'watched_files',
        sa.Column('source_id', sa.String(length=32),
                  sa.ForeignKey('watched_folders.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('rel_path', sa.String(length=1024), nullable=False),
        sa.Column('file_id', sa.String(length=12), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('last_synced_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('source_id', 'rel_path'),
    )


def downgrade() -> None:
    op.drop_table('watched_files')
    op.drop_index(
        'ix_watched_folders_user_id', table_name='watched_folders')
    op.drop_table('watched_folders')
