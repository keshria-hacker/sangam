"""Phase 7 P7-2b: mobile QR pairing request binding.

Revision ID: p72b1a2c3d4e
Revises: a75c0ffee001
Create Date: 2026-12-12

Column adds on ``pending_pairings`` (mirror create_all exactly):
128-bit QR secret hash, requesting device IP/UA approval binds to,
and the per-pairing failed-presentation counter (burn limit).
Chain linearised in this batch: f5c0a1b2c3d4 -> p71a1b2c3d4e ->
a7c2e5f19b04 -> a75c0ffee001 -> this (parallel P7-1/P7-2/P7-5
batches had all forked at f5c0a1b2c3d4).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'p72b1a2c3d4e'
down_revision: str | Sequence[str] | None = 'p79ema11c0de'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('pending_pairings', sa.Column('secret_hash', sa.String(64), nullable=True))
    op.create_index('ix_pending_pairings_secret_hash', 'pending_pairings', ['secret_hash'])
    op.add_column('pending_pairings', sa.Column('requested_ip', sa.String(64), nullable=True))
    op.add_column('pending_pairings', sa.Column('requested_ua', sa.String(512), nullable=True))
    op.add_column('pending_pairings', sa.Column('failed_attempts', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    op.drop_column('pending_pairings', 'failed_attempts')
    op.drop_column('pending_pairings', 'requested_ua')
    op.drop_column('pending_pairings', 'requested_ip')
    op.drop_index('ix_pending_pairings_secret_hash', table_name='pending_pairings')
    op.drop_column('pending_pairings', 'secret_hash')
