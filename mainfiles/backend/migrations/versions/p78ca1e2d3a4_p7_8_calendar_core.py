"""p7-8: calendar core tables (merge of the P7-1 / P7-5 heads)

Revision ID: p78ca1e2d3a4
Revises: a75c0ffee001, p71a1b2c3d4e
Create Date: 2026-12-12

Phase 7 P7-8: ``calendar_events`` + ``calendar_subscriptions``
(owner-scoped events with recurrence/reminder JSON, encrypted
subscription URLs). Instants are naive UTC + an IANA timezone column.

This revision also merges the two heads the base carried
(``a75c0ffee001`` P7-5 and ``p71a1b2c3d4e`` P7-1, both children of
``f5c0a1b2c3d4``), restoring a single head. NULL flags and index /
unique-constraint names mirror ``Base.metadata.create_all`` exactly
(see ``tests/test_alembic_chain.py``).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'p78ca1e2d3a4'
down_revision: str | Sequence[str] | None = 'p710a1b2c3d4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'calendar_subscriptions',
        sa.Column('id', sa.String(12), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('url_encrypted', sa.LargeBinary(), nullable=False),
        sa.Column('url_host', sa.String(200), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('last_synced_at', sa.DateTime(), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'calendar_events',
        sa.Column('id', sa.String(12), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('location', sa.String(200), nullable=False),
        sa.Column('starts_at', sa.DateTime(), nullable=False),
        sa.Column('ends_at', sa.DateTime(), nullable=False),
        sa.Column('timezone', sa.String(64), nullable=False),
        sa.Column('all_day', sa.Boolean(), nullable=False),
        sa.Column('color', sa.String(16), nullable=False),
        sa.Column('recurrence_json', sa.Text(), nullable=True),
        sa.Column('reminder_minutes_json', sa.Text(), nullable=False),
        sa.Column('source', sa.String(16), nullable=False),
        sa.Column('external_uid', sa.String(200), nullable=True),
        sa.Column('subscription_id', sa.String(), sa.ForeignKey('calendar_subscriptions.id', ondelete='CASCADE'), index=True, nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('user_id', 'external_uid', name='uq_calendar_events_user_external_uid'),
    )
    op.create_index(
        'ix_calendar_events_user_starts', 'calendar_events',
        ['user_id', 'starts_at'])


def downgrade() -> None:
    op.drop_index('ix_calendar_events_user_starts', table_name='calendar_events')
    op.drop_table('calendar_events')
    op.drop_table('calendar_subscriptions')
