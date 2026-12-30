"""p17-capability: everyday habit tables

Revision ID: p17cap1a2b3c
Revises: p15perf1a2b3
Create Date: 2026-12-14

Mirrors ``backend.everyday`` Habit/HabitCheckin (create_all registers
them at startup; this revision keeps an Alembic-built database equal).
The other everyday tools (PDF/format/password/split) are stateless and
deliberately create no tables.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p17cap1a2b3c"
down_revision: str | Sequence[str] | None = "p15perf1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "habits",
        sa.Column("id", sa.String(12), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("title", sa.String(120), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_habits_user", "habits", ["user_id"])
    op.create_index("ix_habits_user_id", "habits", ["user_id"])
    op.create_table(
        "habit_checkins",
        sa.Column("id", sa.String(12), primary_key=True),
        sa.Column("habit_id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("habit_id", "day", name="uq_habit_checkin_day"),
    )
    op.create_index("ix_habit_checkins_habit", "habit_checkins", ["habit_id"])
    op.create_index("ix_habit_checkins_habit_id", "habit_checkins",
                    ["habit_id"])
    op.create_index("ix_habit_checkins_user_id", "habit_checkins",
                    ["user_id"])


def downgrade() -> None:
    op.drop_table("habit_checkins")
    op.drop_table("habits")
