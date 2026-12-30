"""p13-perf: covering history index, chat-list index, chat-search FTS

Revision ID: p13perf1a2b3
Revises: p8agent2a2b3
Create Date: 2026-12-13

Mirrors ``database.ensure_perf_indexes`` (the startup path): the
history index gains the trailing ``id`` (covering for the ordered
page + revision summary), ``ix_chats_updated_id`` serves the chat
list ordering, and ``messages_fts`` is a derived trigram FTS5 index
over ``messages.content`` kept in sync by triggers. Search verifies
FTS candidates with the exact LIKE predicate, so semantics are
unchanged; SANGAM_CHAT_FTS=0 drops the derived index at startup.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p13perf1a2b3"
down_revision: str | Sequence[str] | None = "p8agent2a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_messages_chat_history")
    op.create_index("ix_messages_chat_history", "messages",
                    ["chat_id", "created_at", "id"])
    op.create_index("ix_chats_updated_id", "chats",
                    [sa.text("updated_at DESC"), "id"])
    op.execute(
        "CREATE VIRTUAL TABLE messages_fts USING fts5("
        "content, content='messages', content_rowid='rowid', "
        "tokenize='trigram')")
    op.execute(
        "CREATE TRIGGER trg_messages_fts_ai AFTER INSERT ON messages "
        "BEGIN INSERT INTO messages_fts(rowid, content) "
        "VALUES (new.rowid, new.content); END")
    op.execute(
        "CREATE TRIGGER trg_messages_fts_ad AFTER DELETE ON messages "
        "BEGIN INSERT INTO messages_fts(messages_fts, rowid, content) "
        "VALUES ('delete', old.rowid, old.content); END")
    op.execute(
        "CREATE TRIGGER trg_messages_fts_au "
        "AFTER UPDATE OF content ON messages BEGIN "
        "INSERT INTO messages_fts(messages_fts, rowid, content) "
        "VALUES ('delete', old.rowid, old.content); "
        "INSERT INTO messages_fts(rowid, content) "
        "VALUES (new.rowid, new.content); END")
    op.execute("INSERT INTO messages_fts(messages_fts) VALUES ('rebuild')")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_messages_fts_au")
    op.execute("DROP TRIGGER IF EXISTS trg_messages_fts_ad")
    op.execute("DROP TRIGGER IF EXISTS trg_messages_fts_ai")
    op.execute("DROP TABLE IF EXISTS messages_fts")
    op.drop_index("ix_chats_updated_id", table_name="chats")
    op.execute("DROP INDEX IF EXISTS ix_messages_chat_history")
    op.create_index("ix_messages_chat_history", "messages",
                    ["chat_id", "created_at"])
