"""Phase 3 batch P3-59 durable-conversations table.

Revision ID: def0ef6cba38
Revises: 7e8617793f56
Create Date: 2026-12-10

New table (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-59 worker created this table via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The model lives in ``backend/durable_conversations.py``
(``DurableConversation``):

- ``durable_conversations`` — one durable conversation checkpoint
  per run (the loop's provider-visible message history as JSON),
  with an assistant-turn count and owner scoping. No foreign key
  to ``agent_runs`` (the durable_tasks precedent).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'def0ef6cba38'
down_revision: str | Sequence[str] | None = '7e8617793f56'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'durable_conversations',
        sa.Column('run_id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('messages_json', sa.Text(), nullable=False),
        sa.Column('turns', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('run_id'),
    )
    op.create_index(
        'ix_durable_conversations_user_id', 'durable_conversations',
        ['user_id'])


def downgrade() -> None:
    op.drop_index(
        'ix_durable_conversations_user_id',
        table_name='durable_conversations')
    op.drop_table('durable_conversations')
