"""p32-auto-agent: run idempotency claim rows

Revision ID: p32auto1a2b3
Revises: p30auto1a2b3
Create Date: 2026-12-16

Mirrors ``run_guardrails.RunIdempotencyClaim`` (create_all
registers it at startup; this revision keeps an Alembic-built
database equal). One row per client intent on automation
run-now / agent delegate / crew start, claimed before any spend
under a unique (user, scope, key-hash) constraint, so a
double-click, a lost-response retry or a concurrent replay
returns the original run instead of starting a second one.
Only the hash of the client key is stored.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p32auto1a2b3"
down_revision: str | Sequence[str] | None = "p30auto1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "run_idempotency_claims",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("key_hash", sa.Text(), nullable=False),
        sa.Column("resource_id", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "scope", "key_hash",
                            name="uq_run_idempotency_claim"),
    )
    op.create_index("ix_run_idempotency_claims_user_id",
                    "run_idempotency_claims", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_run_idempotency_claims_user_id",
                  table_name="run_idempotency_claims")
    op.drop_table("run_idempotency_claims")
