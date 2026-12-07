"""add hook_approvals + phone_approval_tokens tables

Revision ID: 668a2ccbe121
Revises: ee0d4b2b6eb5
Create Date: 2026-12-06

Stabilisation batch 6 (D-STAB6-5): ``HookApprovalRow``
(``hook_monitor.py``) and ``PhoneApprovalTokenRow``
(``phone_approval.py``) are defined but nothing imported either module
at startup, so ``Base.metadata.create_all`` never created the tables
(the batch-1 chain test already recorded the 80-vs-82 table gap). The
startup path now imports both modules, and this revision is the
Alembic mirror: it creates exactly the two tables the Row models
declare, so ``alembic upgrade head`` on an empty DB stays identical
to ``create_all`` (pinned by ``tests/test_alembic_chain.py``).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '668a2ccbe121'
down_revision: str | Sequence[str] | None = 'ee0d4b2b6eb5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'hook_approvals',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('session_id', sa.String(128), nullable=False),
        sa.Column('agent', sa.String(64), nullable=False),
        sa.Column('tool', sa.String(128), nullable=False),
        sa.Column('command_preview', sa.Text(), nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('decision', sa.String(32), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'phone_approval_tokens',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('approval_id', sa.String(64), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False),
        sa.Column('request_fingerprint', sa.String(64), nullable=False),
        sa.Column('used', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        # No separate UniqueConstraint: the model declares
        # unique=True + index=True on token_hash, which create_all
        # renders as ONE unique index (ix_..._token_hash), not a
        # constraint autoindex — the index below is the mirror.
    )
    op.create_index(op.f('ix_phone_approval_tokens_approval_id'),
                    'phone_approval_tokens', ['approval_id'], unique=False)
    op.create_index(op.f('ix_phone_approval_tokens_request_fingerprint'),
                    'phone_approval_tokens', ['request_fingerprint'], unique=False)
    op.create_index(op.f('ix_phone_approval_tokens_token_hash'),
                    'phone_approval_tokens', ['token_hash'], unique=True)


def downgrade() -> None:
    op.drop_index(op.f('ix_phone_approval_tokens_token_hash'),
                  table_name='phone_approval_tokens')
    op.drop_index(op.f('ix_phone_approval_tokens_request_fingerprint'),
                  table_name='phone_approval_tokens')
    op.drop_index(op.f('ix_phone_approval_tokens_approval_id'),
                  table_name='phone_approval_tokens')
    op.drop_table('phone_approval_tokens')
    op.drop_table('hook_approvals')
