"""Phase 3 batch P3-16 crew-runs table.

Revision ID: c9d4e5f6a7b8
Revises: eb6226b27b00
Create Date: 2026-12-10

New table (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-16 worker created this table via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The model lives in ``backend/crew.py`` (``CrewRun``):

- ``crew_runs`` — one row per crew run holding the coordinator's plan,
  workers (as a JSON list in ``workers_json``), merge synthesis,
  budgets and status.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c9d4e5f6a7b8'
down_revision: str | Sequence[str] | None = 'eb6226b27b00'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'crew_runs',
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('coordinator_run_id', sa.Text(), nullable=False),
        sa.Column('repo', sa.Text(), nullable=False),
        sa.Column('task', sa.Text(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('workers_json', sa.Text(), nullable=False),
        sa.Column('synthesis', sa.Text(), nullable=True),
        sa.Column('synthesis_source', sa.Text(), nullable=False),
        sa.Column('tokens', sa.Integer(), nullable=False),
        sa.Column('cost_usd', sa.Float(), nullable=False),
        sa.Column('token_budget', sa.Integer(), nullable=False),
        sa.Column('cost_budget_usd', sa.Float(), nullable=False),
        sa.Column('decomposition', sa.Text(), nullable=False),
        sa.Column('keep_worktrees', sa.Boolean(), nullable=False),
        sa.Column('partial', sa.Boolean(), nullable=False),
        sa.Column('partial_reason', sa.Text(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_crew_runs_user_id', 'crew_runs', ['user_id'])
    op.create_index('ix_crew_runs_coordinator_run_id', 'crew_runs', ['coordinator_run_id'])


def downgrade() -> None:
    op.drop_index('ix_crew_runs_coordinator_run_id', table_name='crew_runs')
    op.drop_index('ix_crew_runs_user_id', table_name='crew_runs')
    op.drop_table('crew_runs')
