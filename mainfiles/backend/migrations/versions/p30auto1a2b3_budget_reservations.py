"""p30-auto-agent: budget reservation rows

Revision ID: p30auto1a2b3
Revises: p22auto1a2b3
Create Date: 2026-12-15

Mirrors ``run_guardrails.BudgetReservation`` (create_all registers
it at startup; this revision keeps an Alembic-built database
equal). A reservation holds a run's worst-case estimate against
its budget from before the model call until settle, closing the
estimate-then-record race where concurrent runs could together
overshoot a hard-stop cap.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p30auto1a2b3"
down_revision: str | Sequence[str] | None = "p22auto1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "budget_reservations",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("budget_id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("reserved_tokens", sa.Integer(), nullable=False),
        sa.Column("reserved_cost_usd", sa.Float(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("settled_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_budget_reservations_budget_id",
                    "budget_reservations", ["budget_id"])
    op.create_index("ix_budget_reservations_user_id",
                    "budget_reservations", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_budget_reservations_user_id",
                  table_name="budget_reservations")
    op.drop_index("ix_budget_reservations_budget_id",
                  table_name="budget_reservations")
    op.drop_table("budget_reservations")
