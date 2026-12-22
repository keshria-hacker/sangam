"""p7-3: account budgets + all-modality usage ledger

Revision ID: b73c0ffee001
Revises: p78ca1e2d3a4
Create Date: 2026-12-12

Phase 7 P7-3 (OmniRoute ADAPT, MIT; hachi ADAPT, Apache-2.0):
``account_budgets`` (per-account daily/monthly soft + hard USD caps,
ask/refuse + unknown-price policies, per-provider/per-model caps)
and ``usage_ledger`` (one row per chat/agent/image/voice/embedding
call: provider/model/tokens/cached tokens/cost-or-unknown/worst-case
estimate/latency/status; no content). Mirror of
``Base.metadata.create_all`` (budgets.py tables register via
database.py init_db imports).

Note: the base already carries two children of ``f5c0a1b2c3d4``
(P7-1 ``p71a1b2c3d4e`` and P7-5 ``p78ca1e2d3a4``); this revision
chains on ``p78ca1e2d3a4`` (the HEAD migration) and the coordinator
rebases the fork at merge time — the chain test's linear-chain pin
fails on the base for that pre-existing fork, not for this revision.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b73c0ffee001"
down_revision: str | Sequence[str] | None = "p78ca1e2d3a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "account_budgets",
        sa.Column("user_id", sa.String(12), nullable=False),
        sa.Column("daily_soft_usd", sa.Float(), nullable=True),
        sa.Column("daily_hard_usd", sa.Float(), nullable=True),
        sa.Column("monthly_soft_usd", sa.Float(), nullable=True),
        sa.Column("monthly_hard_usd", sa.Float(), nullable=True),
        sa.Column("on_hard_cap", sa.String(16), nullable=False),
        sa.Column("unknown_price", sa.String(16), nullable=False),
        sa.Column("per_provider_json", sa.Text(), nullable=True),
        sa.Column("per_model_json", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "usage_ledger",
        sa.Column("id", sa.String(32), nullable=False),
        sa.Column("user_id", sa.String(12), nullable=False),
        sa.Column("modality", sa.String(16), nullable=False),
        sa.Column("provider", sa.String(64), nullable=True),
        sa.Column("model", sa.String(256), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cached_input_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("worst_case_cost_usd", sa.Float(), nullable=True),
        sa.Column("input_price_per_token_usd", sa.Float(), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("error_category", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_usage_ledger_created_at", "usage_ledger",
                    ["created_at"])
    op.create_index("ix_usage_ledger_modality", "usage_ledger", ["modality"])
    op.create_index("ix_usage_ledger_user_created", "usage_ledger",
                    ["user_id", "created_at"])
    op.create_index("ix_usage_ledger_user_id", "usage_ledger", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_usage_ledger_user_id", table_name="usage_ledger")
    op.drop_index("ix_usage_ledger_user_created", table_name="usage_ledger")
    op.drop_index("ix_usage_ledger_modality", table_name="usage_ledger")
    op.drop_index("ix_usage_ledger_created_at", table_name="usage_ledger")
    op.drop_table("usage_ledger")
    op.drop_table("account_budgets")
