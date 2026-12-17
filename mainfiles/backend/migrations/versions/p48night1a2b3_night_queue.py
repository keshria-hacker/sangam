"""p48-night: overnight queue + morning report

Revision ID: p48night1a2b3
Revises: p47tell1a2b3
Create Date: 2026-12-17

Mirrors ``night_models.NightItem`` / ``NightReport`` (create_all
registers them at startup; this revision keeps an Alembic-built
database equal). Pinned night tasks inside explicit caps, claimed
exactly once, and one morning report per user per night.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p48night1a2b3"
down_revision: str | Sequence[str] | None = "p48undo1a2b3"  # P48 seam: single chain after undo journal
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "night_items",
        sa.Column("id", sa.String(16), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("task", sa.Text(), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("budget_usd_cap", sa.Float(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("night_date", sa.String(10), nullable=False),
        sa.Column("run_after", sa.DateTime(), nullable=False),
        sa.Column("run_after_explicit", sa.Boolean(), nullable=False),
        sa.Column("dedupe_key", sa.String(200), nullable=True),
        sa.Column("automation_id", sa.String(32), nullable=False),
        sa.Column("claim_token", sa.String(64), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("model_invoked", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    # Index set mirrors the model exactly (column index=True flags
    # plus the composite indexes).
    op.create_index("ix_night_items_user_id", "night_items", ["user_id"])
    op.create_index("ix_night_items_kind", "night_items", ["kind"])
    op.create_index("ix_night_items_status", "night_items", ["status"])
    op.create_index("ix_night_items_night_date", "night_items", ["night_date"])
    op.create_index("ix_night_items_dedupe_key", "night_items",
                    ["dedupe_key"], unique=True)
    op.create_index("ix_night_items_user_status", "night_items",
                    ["user_id", "status"])
    op.create_index("ix_night_items_user_night", "night_items",
                    ["user_id", "night_date"])
    op.create_index("ix_night_items_due", "night_items",
                    ["status", "run_after"])
    op.create_table(
        "night_reports",
        sa.Column("id", sa.String(16), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("night_date", sa.String(10), nullable=False),
        sa.Column("summary_json", sa.Text(), nullable=False),
        sa.Column("told_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_night_reports_user_id", "night_reports", ["user_id"])
    op.create_index("ix_night_reports_night_date", "night_reports",
                    ["night_date"])
    op.create_index("ix_night_reports_user_night", "night_reports",
                    ["user_id", "night_date"], unique=True)


def downgrade() -> None:
    for index in ("ix_night_reports_user_night",
                  "ix_night_reports_night_date",
                  "ix_night_reports_user_id"):
        op.drop_index(index, table_name="night_reports")
    op.drop_table("night_reports")
    for index in ("ix_night_items_due", "ix_night_items_user_night",
                  "ix_night_items_user_status", "ix_night_items_dedupe_key",
                  "ix_night_items_night_date", "ix_night_items_status",
                  "ix_night_items_kind", "ix_night_items_user_id"):
        op.drop_index(index, table_name="night_items")
    op.drop_table("night_items")
