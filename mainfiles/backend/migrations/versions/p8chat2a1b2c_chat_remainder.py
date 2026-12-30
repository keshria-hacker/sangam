"""p8-chat-2: chats.locked, gotify priority overrides

Revision ID: p8chat2a1b2c
Revises: p8agent1a2b3
Create Date: 2026-12-12

Mirrors ``Base.metadata.create_all`` + ``_add_missing_columns``.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p8chat2a1b2c"
down_revision: str | Sequence[str] | None = "p8research1a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("chats") as batch:
        batch.add_column(sa.Column(
            "locked", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("gotify_channels") as batch:
        batch.add_column(sa.Column(
            "priority_overrides_json", sa.Text(), nullable=False,
            server_default="{}"))


def downgrade() -> None:
    with op.batch_alter_table("gotify_channels") as batch:
        batch.drop_column("priority_overrides_json")
    with op.batch_alter_table("chats") as batch:
        batch.drop_column("locked")
