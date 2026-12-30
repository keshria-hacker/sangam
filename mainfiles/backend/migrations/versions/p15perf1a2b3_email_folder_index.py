"""p15-perf: email folder-count covering index

Revision ID: p15perf1a2b3
Revises: p13perf1a2b3
Create Date: 2026-12-13

Mirrors ``database.ensure_perf_indexes`` + the EmailMessageRow model:
``ix_email_messages_user_folder_seen`` (user_id, folder, seen) makes
the folder count/unread list a covering-index GROUP BY instead of a
Python scan of every mail row (seeded 20,000 emails: 77 -> ~5 ms CPU
for 0.35 MB disk). The P15 files/email content FTS indexes are
opt-in derived tables created/dropped by ensure_perf_indexes only
(SANGAM_FILES_FTS / SANGAM_EMAIL_FTS, default off), so deliberately
no revision creates them — an Alembic-built database must match the
default startup schema.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "p15perf1a2b3"
down_revision: str | Sequence[str] | None = "p13perf1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_email_messages_user_folder_seen", "email_messages",
                    ["user_id", "folder", "seen"])


def downgrade() -> None:
    op.drop_index("ix_email_messages_user_folder_seen",
                  table_name="email_messages")
