"""fix3-chat: undo journal claim/transition timestamp

Revision ID: f3undo1a2b3
Revises: p48night1a2b3
Create Date: 2026-12-18

Mirrors ``undo_journal_models.UndoJournalEntry.updated_at``
(create_all + the idempotent ALTER in database.py register it at
startup; this revision keeps an Alembic-built database equal).
An undo claim orphaned by a dead process (stuck "undoing") is
recovered once its claim is older than ten minutes.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3undo1a2b3"
down_revision: str | Sequence[str] | None = "p48night1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "undo_journal",
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("undo_journal", "updated_at")
