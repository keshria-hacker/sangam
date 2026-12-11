"""p7-13: chat depth — fork tree, compaction marker, background turns

Revision ID: p713a1b2c3d4
Revises: p711a1b2c3d4
Create Date: 2026-12-12

Phase 7 P7-13: ``chats.parent_chat_id`` / ``forked_from_message_id``
(conversation forking tree), ``chats.compacted_through_message_id``
(manual compaction marker), and the ``background_turns`` table
(detached chat turns with steer queue + queued follow-ups).
Mirrors ``Base.metadata.create_all`` for the models in models.py.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p713a1b2c3d4"
down_revision: str | Sequence[str] | None = 'p712a1b2c3d4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("chats") as batch:
        batch.add_column(sa.Column("parent_chat_id", sa.String(), nullable=True))
        batch.add_column(sa.Column("forked_from_message_id", sa.String(12), nullable=True))
        batch.add_column(sa.Column("compacted_through_message_id", sa.String(12), nullable=True))
        batch.create_foreign_key(
            "fk_chats_parent_chat_id", "chats", ["parent_chat_id"], ["id"],
            ondelete="SET NULL")
    op.create_index("ix_chats_parent_chat_id", "chats", ["parent_chat_id"])
    op.create_table(
        "background_turns",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("chat_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("use_tools", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("steer_json", sa.Text(), nullable=False),
        sa.Column("result_message_id", sa.String(12), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_background_turns_chat_id", "background_turns", ["chat_id"])
    op.create_index("ix_background_turns_user_id", "background_turns", ["user_id"])
    op.create_index("ix_background_turns_status", "background_turns", ["status"])


def downgrade() -> None:
    op.drop_index("ix_background_turns_status", table_name="background_turns")
    op.drop_index("ix_background_turns_user_id", table_name="background_turns")
    op.drop_index("ix_background_turns_chat_id", table_name="background_turns")
    op.drop_table("background_turns")
    op.drop_index("ix_chats_parent_chat_id", table_name="chats")
    with op.batch_alter_table("chats") as batch:
        batch.drop_constraint("fk_chats_parent_chat_id", type_="foreignkey")
        batch.drop_column("compacted_through_message_id")
        batch.drop_column("forked_from_message_id")
        batch.drop_column("parent_chat_id")
