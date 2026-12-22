"""p8-agent-1: agent skill bindings, tags, prompts, versions, run agent_id

Revision ID: p8agent1a2b3
Revises: p8big1a2b3c4
Create Date: 2026-12-12

Mirrors ``Base.metadata.create_all`` + ``_add_missing_columns``.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p8agent1a2b3"
down_revision: str | Sequence[str] | None = "p8eval1a2b3c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("custom_agents") as batch:
        batch.add_column(sa.Column("skill_names", sa.Text(), nullable=True))
        batch.add_column(sa.Column("tags", sa.Text(), nullable=True))
        batch.add_column(sa.Column("suggested_prompts", sa.Text(), nullable=True))
        batch.add_column(sa.Column(
            "config_version", sa.Integer(), nullable=False, server_default="1"))
    with op.batch_alter_table("agent_runs") as batch:
        batch.add_column(sa.Column("agent_id", sa.String(12), nullable=True))
    op.create_index("ix_agent_runs_agent_id", "agent_runs", ["agent_id"])
    op.create_table(
        "custom_agent_versions",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("agent_id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(12), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["agent_id"], ["custom_agents.id"],
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_custom_agent_versions_agent_id",
                    "custom_agent_versions", ["agent_id"])
    op.create_index("ix_custom_agent_versions_user_id",
                    "custom_agent_versions", ["user_id"])
    op.create_index("ix_agent_version_unique", "custom_agent_versions",
                    ["agent_id", "version"], unique=True)


def downgrade() -> None:
    op.drop_table("custom_agent_versions")
    op.drop_index("ix_agent_runs_agent_id", table_name="agent_runs")
    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_column("agent_id")
    with op.batch_alter_table("custom_agents") as batch:
        batch.drop_column("config_version")
        batch.drop_column("suggested_prompts")
        batch.drop_column("tags")
        batch.drop_column("skill_names")
