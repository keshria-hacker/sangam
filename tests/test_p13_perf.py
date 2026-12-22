"""Phase 13 P13-PERF: history indexes + chat-search FTS, semantics pinned.

Closes the P12-PERF measured-not-landed leftovers (docs/planning/
phase12/P12-PERF.md). Re-measured on base 0e00e50c with a seeded
5,000-chat / 60,000-message database (CPU medians):

- chat list ORDER BY updated_at DESC, id LIMIT 101: 1.01 ms (SCAN +
  temp B-tree) -> 0.14 ms with ix_chats_updated_id.
- 10,000-message detail page: 0.30 -> 0.11 ms; history summary
  (count + group_concat over the ordered ids): 9.58 -> 1.40 ms when
  ix_messages_chat_history grows (chat_id, created_at) ->
  (chat_id, created_at, id) and becomes covering.
- chat search, no match / rare match at 60k messages: 53.7 / 90.7 ms
  (content LIKE scan per chat) -> ~2.2 / 2.6 ms with a trigram FTS5
  index. Trigram (not unicode61) because it indexes every 3-character
  sequence, so a quoted-phrase MATCH is a substring candidate filter;
  the clause still verifies candidates with the exact LIKE predicate,
  so search semantics are byte-identical to the old icontains scan
  (including SQLite LIKE's ASCII-only case folding). Terms shorter
  than 3 characters, a missing FTS table, or the SANGAM_CHAT_FTS=0
  kill switch all fall back to the plain LIKE scan.

Honest cost: the trigram index is large (seeded DB 39 MB -> 107 MB)
and the one-time backfill measured 3.9 s CPU at 60k messages. It is a
derived index only: dropping it loses nothing, and the kill switch
does exactly that.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _seed(path: Path, *, old_index: bool = False) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE chats (id VARCHAR(12) PRIMARY KEY, title VARCHAR(255),
            model VARCHAR(64), updated_at DATETIME, archived_at DATETIME,
            owner_id VARCHAR(12), project_id VARCHAR(12));
        CREATE TABLE messages (id VARCHAR(12) PRIMARY KEY,
            chat_id VARCHAR(12), role VARCHAR(16), content TEXT,
            created_at DATETIME);
        """
    )
    if old_index:
        con.execute(
            "CREATE INDEX ix_messages_chat_history "
            "ON messages (chat_id, created_at)")
    rows = [
        ("aaaaaaaaaaa1", "Alpha chat", "Hello World, needleXYZ here"),
        ("aaaaaaaaaaa2", "Beta", "100% sure_now, café Über, नमस्ते दुनिया"),
        ("aaaaaaaaaaa3", "Gamma needleXYZ", "plain text only"),
        ("aaaaaaaaaaa4", "Delta", 'say "hi" there\nsecond line foo-bar'),
    ]
    for i, (cid, title, content) in enumerate(rows):
        con.execute(
            "INSERT INTO chats VALUES (?,?,?,?,NULL,NULL,NULL)",
            (cid, title, "", f"2026-12-0{i + 1} 00:00:00"))
        con.execute(
            "INSERT INTO messages VALUES (?,?,?,?,?)",
            (f"bbbbbbbbbbb{i}", cid, "user", content,
             "2026-12-01 00:00:00"))
    con.commit()
    con.close()


def _ensure(path: Path) -> None:
    from backend.database import ensure_perf_indexes
    from sqlalchemy.ext.asyncio import create_async_engine

    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            async with engine.begin() as conn:
                await ensure_perf_indexes(conn)
        finally:
            await engine.dispose()

    asyncio.run(run())


def _index_cols(path: Path, name: str) -> list[str]:
    con = sqlite3.connect(path)
    try:
        return [r[2] for r in con.execute(f"PRAGMA index_info({name})")]
    finally:
        con.close()


def _search_ids(path: Path, term: str) -> list[str]:
    """Chat ids chat_text_matches selects, via the real clause builder."""
    from backend.api_routes.common import chat_text_matches
    from backend.models import Chat
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import (
        async_sessionmaker,
        create_async_engine,
    )

    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            maker = async_sessionmaker(engine)
            async with maker() as session:
                rows = await session.scalars(
                    select(Chat.id).where(chat_text_matches(term))
                    .order_by(Chat.id))
                return list(rows)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _like_ids(path: Path, term: str) -> list[str]:
    # P22-RAG-EXTRACT: non-ASCII terms match any common case form
    # (SQLite LIKE folds ASCII only); oracle = union over forms.
    variants = [term] if term.isascii() else list(dict.fromkeys(
        [term, term.lower(), term.upper(), term.capitalize(),
         term.title(), term.casefold()]))
    found: set[str] = set()
    con = sqlite3.connect(path)
    try:
        for variant in variants:
            esc = (variant.replace("\\", "\\\\").replace("%", "\\%")
                   .replace("_", "\\_"))
            found.update(r[0] for r in con.execute(
                "SELECT id FROM chats WHERE "
                "(title LIKE ? ESCAPE '\\' OR "
                "EXISTS (SELECT 1 FROM messages WHERE chat_id = chats.id "
                "AND content LIKE ? ESCAPE '\\'))",
                (f"%{esc}%", f"%{esc}%")))
        return sorted(found)
    finally:
        con.close()


# --- index definitions ------------------------------------------------------

def test_history_and_chat_list_index_shapes():
    from backend.models import chat_list_index, message_history_index

    assert [c.name for c in message_history_index.columns] == [
        "chat_id", "created_at", "id"]
    assert [c.name for c in chat_list_index.columns] == ["updated_at", "id"]
    # The list query orders updated_at DESC, id ASC; the index must
    # carry that direction or SQLite still sorts.
    from sqlalchemy.dialects import sqlite
    from sqlalchemy.schema import CreateIndex

    ddl = str(CreateIndex(chat_list_index).compile(dialect=sqlite.dialect()))
    assert "updated_at DESC" in ddl


def test_ensure_upgrades_old_history_index_and_adds_chat_list(tmp_path):
    db = tmp_path / "old.db"
    _seed(db, old_index=True)
    _ensure(db)
    assert _index_cols(db, "ix_messages_chat_history") == [
        "chat_id", "created_at", "id"]
    assert _index_cols(db, "ix_chats_updated_id") == ["updated_at", "id"]
    # Idempotent: a second startup pass changes nothing and succeeds.
    _ensure(db)
    assert _index_cols(db, "ix_messages_chat_history") == [
        "chat_id", "created_at", "id"]


# --- FTS search: identical semantics, trigger-synced ------------------------

_TERMS = [
    "needleXYZ", "NEEDLEXYZ", "% sure_", "café", "CAFÉ", "मस्ते",
    '"hi"', "o-b", "second line", "zzqqx", "hi", "e", "%", "_",
]


def test_fts_search_matches_like_semantics_exactly(tmp_path):
    from backend import database

    db = tmp_path / "fts.db"
    _seed(db)
    _ensure(db)
    assert database.chat_fts_ready()
    con = sqlite3.connect(db)
    names = {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE name LIKE 'messages_fts%' "
        "OR name LIKE 'trg_messages_fts%'")}
    con.close()
    assert "messages_fts" in names
    assert {"trg_messages_fts_ai", "trg_messages_fts_ad",
            "trg_messages_fts_au"} <= names
    for term in _TERMS:
        assert _search_ids(db, term) == _like_ids(db, term), term


def test_fts_triggers_track_insert_update_delete(tmp_path):
    db = tmp_path / "sync.db"
    _seed(db)
    _ensure(db)
    con = sqlite3.connect(db)
    con.execute(
        "INSERT INTO messages VALUES ('bbbbbbbbbbb9','aaaaaaaaaaa4',"
        "'user','fresh wombat text','2026-12-02 00:00:00')")
    con.commit()
    assert _search_ids(db, "wombat") == ["aaaaaaaaaaa4"]
    con.execute(
        "UPDATE messages SET content='now a platypus' "
        "WHERE id='bbbbbbbbbbb9'")
    con.commit()
    assert _search_ids(db, "wombat") == []
    assert _search_ids(db, "platypus") == ["aaaaaaaaaaa4"]
    con.execute("DELETE FROM messages WHERE id='bbbbbbbbbbb9'")
    con.commit()
    con.close()
    assert _search_ids(db, "platypus") == []


def test_kill_switch_drops_fts_and_search_falls_back(tmp_path, monkeypatch):
    from backend import database

    db = tmp_path / "kill.db"
    _seed(db)
    _ensure(db)
    assert database.chat_fts_ready()
    monkeypatch.setenv("SANGAM_CHAT_FTS", "0")
    _ensure(db)
    assert not database.chat_fts_ready()
    con = sqlite3.connect(db)
    names = {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE name LIKE 'messages_fts%' "
        "OR name LIKE 'trg_messages_fts%'")}
    con.close()
    assert names == set()
    for term in _TERMS:
        assert _search_ids(db, term) == _like_ids(db, term), term
    # Re-enabling rebuilds the derived index from the messages table.
    monkeypatch.delenv("SANGAM_CHAT_FTS")
    _ensure(db)
    assert database.chat_fts_ready()
    assert _search_ids(db, "needleXYZ") == _like_ids(db, "needleXYZ")


def test_search_without_fts_table_uses_like(tmp_path):
    """A database init_db never touched (no FTS, flag off) still works."""
    from backend import database

    db = tmp_path / "plain.db"
    _seed(db)
    database._set_chat_fts_ready(False)
    for term in _TERMS:
        assert _search_ids(db, term) == _like_ids(db, term), term
