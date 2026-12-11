"""p7-2: personal API tokens + TOTP 2FA tables

Revision ID: a7c2e5f19b04
Revises: a75c0ffee001
Create Date: 2026-12-12

Phase 7 P7-2 security foundation: creates the 3 tables
``backend/account_security.py`` adds to ``create_all`` —
``personal_api_tokens`` (scoped PATs, SHA-256 hash only),
``totp_credentials`` (Fernet-encrypted secret, pending until verified)
and ``totp_recovery_codes`` (SHA-256 hash only, single-use).

NULL flags match ``create_all`` exactly: non-Optional ``Mapped[...]``
columns are NOT NULL; only the explicitly ``nullable=True`` columns
(expires/last-used/revoked/used timestamps, ``last_counter``,
``enabled_at``) are nullable. Unique+index columns mirror
SQLAlchemy's unique index (``ix_<table>_<column>``).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a7c2e5f19b04'
down_revision: str | Sequence[str] | None = 'f5c0a1b2c3d4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'personal_api_tokens',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('user_id', sa.String(64), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False),
        sa.Column('prefix', sa.String(16), nullable=False),
        sa.Column('scopes_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=True),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
    )
    op.create_index(
        'ix_personal_api_tokens_user_id', 'personal_api_tokens', ['user_id'])
    op.create_index(
        'ix_personal_api_tokens_token_hash', 'personal_api_tokens',
        ['token_hash'], unique=True)
    op.create_table(
        'totp_credentials',
        sa.Column('user_id', sa.String(64), primary_key=True),
        sa.Column('secret_encrypted', sa.LargeBinary(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('last_counter', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('enabled_at', sa.DateTime(), nullable=True),
    )
    op.create_table(
        'totp_recovery_codes',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('user_id', sa.String(64), nullable=False),
        sa.Column('code_hash', sa.String(64), nullable=False),
        sa.Column('used_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index(
        'ix_totp_recovery_codes_user_id', 'totp_recovery_codes', ['user_id'])
    op.create_index(
        'ix_totp_recovery_codes_code_hash', 'totp_recovery_codes',
        ['code_hash'], unique=True)


def downgrade() -> None:
    op.drop_index('ix_totp_recovery_codes_code_hash', table_name='totp_recovery_codes')
    op.drop_index('ix_totp_recovery_codes_user_id', table_name='totp_recovery_codes')
    op.drop_table('totp_recovery_codes')
    op.drop_table('totp_credentials')
    op.drop_index('ix_personal_api_tokens_token_hash', table_name='personal_api_tokens')
    op.drop_index('ix_personal_api_tokens_user_id', table_name='personal_api_tokens')
    op.drop_table('personal_api_tokens')
