"""p7-18: proof/egress ledgers, abstention decisions, improvement loop

Revision ID: p718a1b2c3d4
Revises: p717a1b2c3d4
Create Date: 2026-12-12

Mirrors ``Base.metadata.create_all`` for the tables in ``ledgers.py``.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p718a1b2c3d4"
down_revision: str | Sequence[str] | None = "p717a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "egress_events",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("run_kind", sa.String(), nullable=False),
        sa.Column("run_ref", sa.String(), nullable=False),
        sa.Column("destination_kind", sa.String(), nullable=False),
        sa.Column("destination_label", sa.String(), nullable=False),
        sa.Column("host", sa.String(), nullable=False),
        sa.Column("locality", sa.String(), nullable=False),
        sa.Column("categories_json", sa.String(), nullable=False),
        sa.Column("bytes_approx", sa.Integer(), nullable=False),
        sa.Column("redactions_json", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_egress_events_user_id", "egress_events", ["user_id"])
    op.create_index("ix_egress_events_run_ref", "egress_events", ["run_ref"])
    op.create_table(
        "abstention_decisions",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("gate", sa.String(), nullable=False),
        sa.Column("subject_ref", sa.String(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("acted", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("detail_json", sa.String(), nullable=False),
        sa.Column("outcome", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_abstention_decisions_user_id",
                    "abstention_decisions", ["user_id"])
    op.create_index("ix_abstention_decisions_gate",
                    "abstention_decisions", ["gate"])
    op.create_index("ix_abstention_decisions_subject_ref",
                    "abstention_decisions", ["subject_ref"])
    op.create_table(
        "improvement_proposals",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("change_json", sa.String(), nullable=False),
        sa.Column("eval_cases_json", sa.String(), nullable=False),
        sa.Column("eval_result_json", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_improvement_proposals_user_id",
                    "improvement_proposals", ["user_id"])
    op.create_table(
        "ledger_state",
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("value_json", sa.String(), nullable=False),
        sa.Column("prior_json", sa.String(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "key"),
    )


def downgrade() -> None:
    op.drop_table("ledger_state")
    op.drop_index("ix_improvement_proposals_user_id",
                  table_name="improvement_proposals")
    op.drop_table("improvement_proposals")
    op.drop_index("ix_abstention_decisions_subject_ref",
                  table_name="abstention_decisions")
    op.drop_index("ix_abstention_decisions_gate",
                  table_name="abstention_decisions")
    op.drop_index("ix_abstention_decisions_user_id",
                  table_name="abstention_decisions")
    op.drop_table("abstention_decisions")
    op.drop_index("ix_egress_events_run_ref", table_name="egress_events")
    op.drop_index("ix_egress_events_user_id", table_name="egress_events")
    op.drop_table("egress_events")
