"""p47-telling: proactive telling queue

Revision ID: p47tell1a2b3
Revises: p32auto1a2b3
Create Date: 2026-12-17

Mirrors ``telling_models.TellingEvent`` (create_all registers it at
startup; this revision keeps an Alembic-built database equal). One
row per thing Sangam decided is worth telling the user about, with
importance, quiet-hours delivery time, dedupe key, acknowledgement
and the one re-tell escalation stamp.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p47tell1a2b3"
down_revision: str | Sequence[str] | None = "p32auto1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "telling_events",
        sa.Column("id", sa.String(16), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("importance", sa.String(16), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("dedupe_key", sa.String(200), nullable=False),
        sa.Column("surface", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("deliver_after", sa.DateTime(), nullable=False),
        sa.Column("repeat_count", sa.Integer(), nullable=False),
        sa.Column("shown_count", sa.Integer(), nullable=False),
        sa.Column("spoken", sa.Boolean(), nullable=False),
        sa.Column("escalated_at", sa.DateTime(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("ack_via", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    # Index set mirrors the model exactly (column index=True flags
    # plus the two composite indexes).
    op.create_index("ix_telling_events_user_id", "telling_events", ["user_id"])
    op.create_index("ix_telling_events_source", "telling_events", ["source"])
    op.create_index("ix_telling_events_importance",
                    "telling_events", ["importance"])
    op.create_index("ix_telling_events_dedupe_key",
                    "telling_events", ["dedupe_key"], unique=True)
    op.create_index("ix_telling_events_status", "telling_events", ["status"])
    op.create_index("ix_telling_events_user_status",
                    "telling_events", ["user_id", "status"])
    op.create_index("ix_telling_events_user_deliver",
                    "telling_events", ["user_id", "deliver_after"])


def downgrade() -> None:
    for index in ("ix_telling_events_user_deliver",
                  "ix_telling_events_user_status",
                  "ix_telling_events_status",
                  "ix_telling_events_dedupe_key",
                  "ix_telling_events_importance",
                  "ix_telling_events_source",
                  "ix_telling_events_user_id"):
        op.drop_index(index, table_name="telling_events")
    op.drop_table("telling_events")
