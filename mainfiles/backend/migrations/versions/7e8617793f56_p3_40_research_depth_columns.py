"""Phase 3 batch P3-40 research-job depth columns.

Revision ID: 7e8617793f56
Revises: 4eb30d0e4a56
Create Date: 2026-12-10

New columns (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-40 worker added these columns with no Alembic revision,
which leaves the Alembic mirror behind, so
``test_upgrade_head_matches_create_all`` failed on the merged tree
(column adds break the mirror too — see the P3-33 lesson). The
columns live on ``ResearchJob`` in ``backend/research/deep_research.py``:

- ``research_jobs.depth_mode`` — one of speed/balanced/deep (see
  ``research.depth_widgets.DEPTH_MODES``); the depth dial chosen for
  the run. Server default ``'balanced'`` backfills pre-P3-40 rows,
  matching the model's Python-side default.
- ``research_jobs.domains_json`` — the domain allow-list for the run
  (empty = all web). Server default ``'[]'`` backfills pre-P3-40
  rows, matching the model's Python-side default.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '7e8617793f56'
down_revision: str | Sequence[str] | None = '4eb30d0e4a56'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'research_jobs',
        sa.Column('depth_mode', sa.String(length=16),
                  server_default='balanced', nullable=False))
    op.add_column(
        'research_jobs',
        sa.Column('domains_json', sa.Text(),
                  server_default='[]', nullable=False))


def downgrade() -> None:
    op.drop_column('research_jobs', 'domains_json')
    op.drop_column('research_jobs', 'depth_mode')
