"""p7-17: polish cluster — group conversations/messages, podcast episodes

Revision ID: p717a1b2c3d4
Revises: p713a1b2c3d4
Create Date: 2026-12-12

Mirrors ``Base.metadata.create_all`` for the tables in
``polish_cluster.py``. The ntfy channel reuses ``notify_channels``
(no schema change) and notification ingress reuses ``notifications``.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p717a1b2c3d4"
down_revision: str | Sequence[str] | None = 'p714a1b2c3d4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "group_conversations",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("participants_json", sa.String(), nullable=False),
        sa.Column("order_mode", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_group_conversations_user_id",
                    "group_conversations", ["user_id"])
    op.create_table(
        "group_messages",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("group_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("speaker_id", sa.String(), nullable=False),
        sa.Column("speaker_name", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("round_no", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("versions_json", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_group_messages_group_id", "group_messages", ["group_id"])
    op.create_index("ix_group_messages_user_id", "group_messages", ["user_id"])
    op.create_table(
        "podcast_episodes",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("topic", sa.String(), nullable=False),
        sa.Column("source_text", sa.String(), nullable=False),
        sa.Column("profile_json", sa.String(), nullable=False),
        sa.Column("speakers_json", sa.String(), nullable=False),
        sa.Column("script_json", sa.String(), nullable=False),
        sa.Column("script_source", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_podcast_episodes_user_id", "podcast_episodes", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_podcast_episodes_user_id", table_name="podcast_episodes")
    op.drop_table("podcast_episodes")
    op.drop_index("ix_group_messages_user_id", table_name="group_messages")
    op.drop_index("ix_group_messages_group_id", table_name="group_messages")
    op.drop_table("group_messages")
    op.drop_index("ix_group_conversations_user_id",
                  table_name="group_conversations")
    op.drop_table("group_conversations")
