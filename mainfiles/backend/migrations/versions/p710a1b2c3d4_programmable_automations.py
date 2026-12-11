"""Phase 7 P7-10: programmable automations.

Revision ID: p710a1b2c3d4
Revises: a7c2e5f19b04
Create Date: 2026-12-12

Mirrors ``Base.metadata.create_all`` exactly (see
``tests/test_alembic_chain.py``):

- ``automations.expires_at`` — optional end date; after it the
  automation disables itself instead of firing.
- ``automations.check_state_json`` — persisted cheap-check state
  (hash/excerpt/condition) the next check compares against.
- ``automations.total_runs`` / ``model_runs`` — cap counters.
- ``automation_runs`` — per-execution history with state
  before/after, bounded diff, and ``model_invoked`` evidence.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'p710a1b2c3d4'
down_revision: str | Sequence[str] | None = 'a75c0ffee001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('automations', sa.Column('expires_at', sa.DateTime(), nullable=True))
    op.add_column('automations', sa.Column('check_state_json', sa.Text(), nullable=False, server_default='{}'))
    op.add_column('automations', sa.Column('total_runs', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('automations', sa.Column('model_runs', sa.Integer(), nullable=False, server_default='0'))
    op.create_table(
        'automation_runs',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('automation_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.String(length=12), nullable=False),
        sa.Column('status', sa.String(length=24), nullable=False),
        sa.Column('changed', sa.Boolean(), nullable=False),
        sa.Column('model_invoked', sa.Boolean(), nullable=False),
        sa.Column('state_before_json', sa.Text(), nullable=False),
        sa.Column('state_after_json', sa.Text(), nullable=False),
        sa.Column('diff_text', sa.Text(), nullable=False),
        sa.Column('detail', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['automation_id'], ['automations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_automation_runs_automation_id', 'automation_runs', ['automation_id'])
    op.create_index('ix_automation_runs_user_id', 'automation_runs', ['user_id'])
    op.create_index('ix_automation_runs_status', 'automation_runs', ['status'])
    op.create_index('ix_automation_runs_created_at', 'automation_runs', ['created_at'])


def downgrade() -> None:
    op.drop_index('ix_automation_runs_created_at', table_name='automation_runs')
    op.drop_index('ix_automation_runs_status', table_name='automation_runs')
    op.drop_index('ix_automation_runs_user_id', table_name='automation_runs')
    op.drop_index('ix_automation_runs_automation_id', table_name='automation_runs')
    op.drop_table('automation_runs')
    op.drop_column('automations', 'model_runs')
    op.drop_column('automations', 'total_runs')
    op.drop_column('automations', 'check_state_json')
    op.drop_column('automations', 'expires_at')
