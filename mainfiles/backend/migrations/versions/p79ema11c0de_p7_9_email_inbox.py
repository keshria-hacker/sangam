"""p7-9: email inbox tables (merge of the three heads the base carried)

Revision ID: p79ema11c0de
Revises: a7c2e5f19b04, b73c0ffee001, p71a1b2c3d4e
Create Date: 2026-12-12

Phase 7 P7-9: ``email_accounts`` (encrypted app password, IMAP/SMTP
host+port+TLS mode), ``email_messages`` (bounded synced headers+body,
triage columns), ``email_attachments`` (bounded stored content) and
``email_drafts`` (never auto-sent; explicit user send only).

This revision also merges the three heads the base carried
(``a7c2e5f19b04`` P7-2, ``b73c0ffee001`` P7-3 via P7-8/P7-10, and
``p71a1b2c3d4e`` P7-1), restoring a single head. NULL flags and
index / unique-constraint names mirror ``Base.metadata.create_all``
exactly (see ``tests/test_alembic_chain.py``).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'p79ema11c0de'
down_revision: str | Sequence[str] | None = (
    'a7c2e5f19b04', 'b73c0ffee001', 'p71a1b2c3d4e')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'email_accounts',
        sa.Column('id', sa.String(12), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('label', sa.String(120), nullable=False),
        sa.Column('email_address', sa.String(320), nullable=False),
        sa.Column('username', sa.String(320), nullable=False),
        sa.Column('password_encrypted', sa.LargeBinary(), nullable=False),
        sa.Column('imap_host', sa.String(253), nullable=False),
        sa.Column('imap_port', sa.Integer(), nullable=False),
        sa.Column('imap_security', sa.String(16), nullable=False),
        sa.Column('smtp_host', sa.String(253), nullable=False),
        sa.Column('smtp_port', sa.Integer(), nullable=False),
        sa.Column('smtp_security', sa.String(16), nullable=False),
        sa.Column('smtp_username', sa.String(320), nullable=False),
        sa.Column('from_name', sa.String(120), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('last_synced_at', sa.DateTime(), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('user_id', 'email_address', 'imap_host', name='uq_email_accounts_user_addr_host'),
    )
    op.create_table(
        'email_messages',
        sa.Column('id', sa.String(12), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('account_id', sa.String(), sa.ForeignKey('email_accounts.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('folder', sa.String(200), nullable=False),
        sa.Column('uid', sa.Integer(), nullable=False),
        sa.Column('message_id', sa.String(500), nullable=False),
        sa.Column('subject', sa.String(500), nullable=False),
        sa.Column('sender', sa.String(320), nullable=False),
        sa.Column('sender_name', sa.String(200), nullable=False),
        sa.Column('recipients_json', sa.Text(), nullable=False),
        sa.Column('cc_json', sa.Text(), nullable=False),
        sa.Column('date_at', sa.DateTime(), nullable=True),
        sa.Column('seen', sa.Boolean(), nullable=False),
        sa.Column('flagged', sa.Boolean(), nullable=False),
        sa.Column('snippet', sa.String(300), nullable=False),
        sa.Column('body_text', sa.Text(), nullable=False),
        sa.Column('body_truncated', sa.Boolean(), nullable=False),
        sa.Column('headers_json', sa.Text(), nullable=False),
        sa.Column('triage_category', sa.String(32), nullable=False),
        sa.Column('triage_priority', sa.String(16), nullable=False),
        sa.Column('triage_summary', sa.Text(), nullable=False),
        sa.Column('triage_source', sa.String(16), nullable=False),
        sa.Column('triaged_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('account_id', 'folder', 'uid', name='uq_email_messages_account_folder_uid'),
    )
    op.create_index(
        'ix_email_messages_user_date', 'email_messages',
        ['user_id', 'date_at'])
    op.create_table(
        'email_attachments',
        sa.Column('id', sa.String(12), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('message_id', sa.String(), sa.ForeignKey('email_messages.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('filename', sa.String(300), nullable=False),
        sa.Column('content_type', sa.String(120), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('stored', sa.Boolean(), nullable=False),
        sa.Column('content', sa.LargeBinary(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'email_drafts',
        sa.Column('id', sa.String(12), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('account_id', sa.String(), sa.ForeignKey('email_accounts.id', ondelete='SET NULL'), index=True, nullable=True),
        sa.Column('reply_to_message_id', sa.String(), sa.ForeignKey('email_messages.id', ondelete='SET NULL'), index=True, nullable=True),
        sa.Column('to_json', sa.Text(), nullable=False),
        sa.Column('cc_json', sa.Text(), nullable=False),
        sa.Column('subject', sa.String(500), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('attachments_json', sa.Text(), nullable=False),
        sa.Column('in_reply_to', sa.String(500), nullable=False),
        sa.Column('references', sa.Text(), nullable=False),
        sa.Column('source', sa.String(16), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('sent_at', sa.DateTime(), nullable=True),
        sa.Column('send_error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('email_drafts')
    op.drop_table('email_attachments')
    op.drop_index('ix_email_messages_user_date', table_name='email_messages')
    op.drop_table('email_messages')
    op.drop_table('email_accounts')
