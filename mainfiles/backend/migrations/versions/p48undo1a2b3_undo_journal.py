"""p48-undo: persistent undo journal

Revision ID: p48undo1a2b3
Revises: p47tell1a2b3
Create Date: 2026-12-17

Mirrors ``undo_journal_models.UndoJournalEntry`` (create_all
registers it at startup; this revision keeps an Alembic-built
database equal). One row per reversible action, owner-scoped, with
the secret-scrubbed inverse payload and the exactly-once status.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p48undo1a2b3"
down_revision: str | Sequence[str] | None = "p47tell1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "undo_journal",
        sa.Column("id", sa.String(16), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("surface", sa.String(32), nullable=False),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("inverse_kind", sa.String(32), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("actor", sa.String(16), nullable=False),
        sa.Column("undone_via", sa.String(16), nullable=False),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("undone_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    # Index set mirrors the model exactly (column index=True flags
    # plus the two composite indexes).
    op.create_index("ix_undo_journal_user_id", "undo_journal", ["user_id"])
    op.create_index("ix_undo_journal_action", "undo_journal", ["action"])
    op.create_index("ix_undo_journal_status", "undo_journal", ["status"])
    op.create_index("ix_undo_journal_user_status", "undo_journal",
                    ["user_id", "status"])
    op.create_index("ix_undo_journal_user_created", "undo_journal",
                    ["user_id", "created_at"])


def downgrade() -> None:
    for index in ("ix_undo_journal_user_created",
                  "ix_undo_journal_user_status",
                  "ix_undo_journal_status",
                  "ix_undo_journal_action",
                  "ix_undo_journal_user_id"):
        op.drop_index(index, table_name="undo_journal")
    op.drop_table("undo_journal")
