"""p8-research-1: learner_progress table

Revision ID: p8research1a
Revises: p8agent1a2b3
Create Date: 2026-12-12

Mirrors ``Base.metadata.create_all`` for ``learn/progress.py``.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p8research1a"
down_revision: str | Sequence[str] | None = "p8life1a2b3c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "learner_progress",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("topic_key", sa.Text(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("position", sa.Float(), nullable=False),
        sa.Column("position_label", sa.Text(), nullable=False),
        sa.Column("completed", sa.Integer(), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_learner_progress_user_id", "learner_progress",
                    ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_learner_progress_user_id",
                  table_name="learner_progress")
    op.drop_table("learner_progress")
