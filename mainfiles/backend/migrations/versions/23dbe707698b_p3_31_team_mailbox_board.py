"""Phase 3 batch P3-31 team mailbox / board / monitor tables.

Revision ID: 23dbe707698b
Revises: 64b856af8c73
Create Date: 2026-12-10

New tables (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-31 worker created these tables via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The models live in ``backend/team_mailbox.py``
(``TeamMessage``, ``TeamTask``, ``TeamAgentModel``):

- ``team_messages`` — one inter-agent message in a team's mailbox
  (inbox/outbox semantics, owner-scoped, optionally run-linked).
- ``team_tasks`` — one kanban card: a team task, optionally linked
  to a run; ``column`` is todo / doing / blocked / done.
- ``team_agent_models`` — one persisted per-agent model override
  per (account, team, agent), keyed by the three ids.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '23dbe707698b'
down_revision: str | Sequence[str] | None = '64b856af8c73'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'team_messages',
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('team_id', sa.Text(), nullable=False),
        sa.Column('sender_agent', sa.Text(), nullable=False),
        sa.Column('recipient_agent', sa.Text(), nullable=False),
        sa.Column('subject', sa.Text(), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('run_id', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_team_messages_user_id', 'team_messages', ['user_id'])
    op.create_index('ix_team_messages_team_id', 'team_messages', ['team_id'])
    op.create_index(
        'ix_team_messages_recipient_agent', 'team_messages',
        ['recipient_agent'])
    op.create_table(
        'team_tasks',
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('team_id', sa.Text(), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('owner_agent', sa.Text(), nullable=False),
        sa.Column('column', sa.Text(), nullable=False),
        sa.Column('run_id', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_team_tasks_user_id', 'team_tasks', ['user_id'])
    op.create_index('ix_team_tasks_team_id', 'team_tasks', ['team_id'])
    op.create_index(
        'ix_team_tasks_owner_agent', 'team_tasks', ['owner_agent'])
    op.create_table(
        'team_agent_models',
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('team_id', sa.Text(), nullable=False),
        sa.Column('agent_id', sa.Text(), nullable=False),
        sa.Column('model', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('user_id', 'team_id', 'agent_id'),
    )


def downgrade() -> None:
    op.drop_table('team_agent_models')
    op.drop_index('ix_team_tasks_owner_agent', table_name='team_tasks')
    op.drop_index('ix_team_tasks_team_id', table_name='team_tasks')
    op.drop_index('ix_team_tasks_user_id', table_name='team_tasks')
    op.drop_table('team_tasks')
    op.drop_index(
        'ix_team_messages_recipient_agent', table_name='team_messages')
    op.drop_index('ix_team_messages_team_id', table_name='team_messages')
    op.drop_index('ix_team_messages_user_id', table_name='team_messages')
    op.drop_table('team_messages')
