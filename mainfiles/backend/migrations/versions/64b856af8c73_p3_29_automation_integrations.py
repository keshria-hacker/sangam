"""Phase 3 batch P3-29 automation-integrations tables.

Revision ID: 64b856af8c73
Revises: 249ad16e97c4
Create Date: 2026-12-10

New tables (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-29 worker created these tables via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The models live in ``backend/automation_integrations.py``
(``AutomationIntegration``, ``IntegrationPostAttempt``):

- ``automation_integrations`` — one result-posting integration
  (Slack / GitHub / webhook-out) owned by one account; the secret
  is stored Fernet-encrypted in ``secret_encrypted``, never plaintext.
- ``integration_post_attempts`` — one post-attempt set per
  (integration, run); ``run_id`` NULL marks a Test post.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '64b856af8c73'
down_revision: str | Sequence[str] | None = '249ad16e97c4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'automation_integrations',
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('type', sa.Text(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('target', sa.Text(), nullable=False),
        sa.Column('secret_encrypted', sa.LargeBinary(), nullable=True),
        sa.Column('trigger_id', sa.Text(), nullable=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_automation_integrations_user_id',
        'automation_integrations', ['user_id'])
    op.create_table(
        'integration_post_attempts',
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('integration_id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('run_id', sa.Text(), nullable=True),
        sa.Column('trigger_id', sa.Text(), nullable=True),
        sa.Column('run_status', sa.Text(), nullable=True),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('http_status', sa.Integer(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_integration_post_attempts_integration_id',
        'integration_post_attempts', ['integration_id'])
    op.create_index(
        'ix_integration_post_attempts_user_id',
        'integration_post_attempts', ['user_id'])


def downgrade() -> None:
    op.drop_index(
        'ix_integration_post_attempts_user_id',
        table_name='integration_post_attempts')
    op.drop_index(
        'ix_integration_post_attempts_integration_id',
        table_name='integration_post_attempts')
    op.drop_table('integration_post_attempts')
    op.drop_index(
        'ix_automation_integrations_user_id',
        table_name='automation_integrations')
    op.drop_table('automation_integrations')
