"""Phase 3 batch P3-21 durable-tasks table.

Revision ID: 96c79842448d
Revises: c9d4e5f6a7b8
Create Date: 2026-12-10

New table (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-21 worker created this table via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The model lives in ``backend/durable_tasks.py``
(``DurableTask``):

- ``durable_tasks`` — one row per durable queued task holding the
  task input (JSON in ``payload_json``), status/claim/retry state,
  the executing run id, and (for ``document`` tasks) the section
  checkpoints in the same row's payload.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '96c79842448d'
down_revision: str | Sequence[str] | None = 'c9d4e5f6a7b8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'durable_tasks',
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('payload_json', sa.Text(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('run_id', sa.Text(), nullable=True),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('max_attempts', sa.Integer(), nullable=False),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('claimed_at', sa.DateTime(), nullable=True),
        sa.Column('claimed_by', sa.Text(), nullable=True),
        sa.Column('next_retry_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_durable_tasks_user_id', 'durable_tasks', ['user_id'])
    op.create_index('ix_durable_tasks_status', 'durable_tasks', ['status'])


def downgrade() -> None:
    op.drop_index('ix_durable_tasks_status', table_name='durable_tasks')
    op.drop_index('ix_durable_tasks_user_id', table_name='durable_tasks')
    op.drop_table('durable_tasks')
