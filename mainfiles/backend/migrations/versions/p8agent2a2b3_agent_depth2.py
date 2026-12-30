"""p8-agent-2: workspace-agent shape, diary, per-model skill bindings

Revision ID: p8agent2a2b3
Revises: p8conn1a2b3c4
Create Date: 2026-12-12

Mirrors ``Base.metadata.create_all`` + ``_add_missing_columns``.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p8agent2a2b3"
down_revision: str | Sequence[str] | None = "p8eval2a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("custom_agents") as batch:
        batch.add_column(sa.Column("avatar_initials", sa.String(4), nullable=True))
        batch.add_column(sa.Column("avatar_color", sa.String(16), nullable=True))
        batch.add_column(sa.Column("background", sa.String(32), nullable=True))
        batch.add_column(sa.Column("voice_id", sa.String(64), nullable=True))
        batch.add_column(sa.Column(
            "share_visibility", sa.String(16), nullable=False,
            server_default="private"))
        batch.add_column(sa.Column("share_token", sa.String(48), nullable=True))
    op.create_index("ix_custom_agents_share_token", "custom_agents",
                    ["share_token"], unique=True)
    op.create_table(
        "custom_agent_diary_entries",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("agent_id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(12), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="note"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["agent_id"], ["custom_agents.id"],
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_custom_agent_diary_entries_agent_id",
                    "custom_agent_diary_entries", ["agent_id"])
    op.create_index("ix_custom_agent_diary_entries_user_id",
                    "custom_agent_diary_entries", ["user_id"])
    op.create_table(
        "model_skill_bindings",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(12), nullable=False),
        sa.Column("model_id", sa.String(128), nullable=False),
        sa.Column("skill_names", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_model_skill_bindings_user_id",
                    "model_skill_bindings", ["user_id"])
    op.create_index("ix_model_skill_bindings_model_id",
                    "model_skill_bindings", ["model_id"])
    op.create_index("ix_model_skill_binding_unique", "model_skill_bindings",
                    ["user_id", "model_id"], unique=True)


def downgrade() -> None:
    op.drop_table("model_skill_bindings")
    op.drop_table("custom_agent_diary_entries")
    op.drop_index("ix_custom_agents_share_token", table_name="custom_agents")
    with op.batch_alter_table("custom_agents") as batch:
        batch.drop_column("share_token")
        batch.drop_column("share_visibility")
        batch.drop_column("voice_id")
        batch.drop_column("background")
        batch.drop_column("avatar_color")
        batch.drop_column("avatar_initials")
