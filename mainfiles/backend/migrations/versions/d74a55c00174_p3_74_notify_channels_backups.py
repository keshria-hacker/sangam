"""p3-74: notification channels + backup runs + gotify matrix/hygiene

Revision ID: d74a55c00174
Revises: c41e9f2a7b08
Create Date: 2026-12-11

Phase F P3-74 (#55): creates ``notify_channels`` +
``notify_delivery_attempts`` (Telegram/Discord/Slack/email on the
P3-66 model) and ``backup_runs`` (scheduled/manual backup records),
and adds the backup/system event toggles + failure-hygiene columns to
``gotify_channels``. NULL flags match ``create_all`` exactly.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d74a55c00174"
down_revision: str | Sequence[str] | None = "c41e9f2a7b08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notify_channels",
        sa.Column("user_id", sa.Text(), primary_key=True),
        sa.Column("channel", sa.Text(), primary_key=True),
        sa.Column("target", sa.Text(), nullable=False),
        sa.Column("secret_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("config_json", sa.Text(), nullable=False),
        sa.Column("events_json", sa.Text(), nullable=False),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.Column("auto_disabled", sa.Boolean(), nullable=False),
        sa.Column("disabled_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "notify_delivery_attempts",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("user_id", sa.Text(), index=True, nullable=False),
        sa.Column("channel", sa.Text(), index=True, nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("attempted_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "backup_runs",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("user_id", sa.Text(), index=True, nullable=False),
        sa.Column("automation_id", sa.Text(), index=True, nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("destination", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("verify_detail", sa.Text(), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("pruned_count", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )
    with op.batch_alter_table("gotify_channels") as batch:
        batch.add_column(sa.Column("notify_backup_succeeded", sa.Boolean(),
                                   nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("notify_backup_failed", sa.Boolean(),
                                   nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("notify_system_alert", sa.Boolean(),
                                   nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("consecutive_failures", sa.Integer(),
                                   nullable=False, server_default="0"))
        batch.add_column(sa.Column("auto_disabled", sa.Boolean(),
                                   nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("disabled_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("gotify_channels") as batch:
        batch.drop_column("disabled_reason")
        batch.drop_column("auto_disabled")
        batch.drop_column("consecutive_failures")
        batch.drop_column("notify_system_alert")
        batch.drop_column("notify_backup_failed")
        batch.drop_column("notify_backup_succeeded")
    op.drop_table("backup_runs")
    op.drop_table("notify_delivery_attempts")
    op.drop_table("notify_channels")
