"""SB-04 (SAFE-0 Batch 1 remainder): data-home, restore quarantine,
concurrent same-chat double-spend.

Laws under test: a mode switch (source/LAN mainfiles vs frozen
SangamData) never opens a silent empty Sangam; both-populated
split-brain warns plainly and merges nothing; a swapped/restored
database and a copied-in database never revive authority
(workflows/automations off, tokens/devices revoked, approvals
expired, allow_always/automatic reset) with a pre-restore snapshot
and plain record; undo/import/restore paths quarantine send and
automatic authority; one atomic claim per chat turn before model
spend, duplicate send intent refused, failed turn frees retry.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import concurrency  # noqa: E402
from backend.data_home import (  # noqa: E402
    db_population,
    reconcile_data_home,
    sibling_db_path,
    sqlite_path_from_url,
)
from backend.restore_quarantine import (  # noqa: E402
    plain_quarantine_summary,
    quarantine_authority_db,
)


def _make_db(path: Path, *, populated: bool = True,
             authority: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    with conn:
        conn.executescript("""
            CREATE TABLE users (id TEXT PRIMARY KEY);
            CREATE TABLE chats (id TEXT PRIMARY KEY);
            CREATE TABLE workflows (id TEXT PRIMARY KEY, enabled INTEGER,
                next_run TEXT, webhook_token TEXT, webhook_secret TEXT);
            CREATE TABLE automations (id TEXT PRIMARY KEY, enabled INTEGER,
                next_run TEXT, running_token TEXT, running_since TEXT);
            CREATE TABLE personal_api_tokens (id TEXT PRIMARY KEY,
                revoked_at TEXT);
            CREATE TABLE paired_devices (id TEXT PRIMARY KEY,
                revoked_at TEXT);
            CREATE TABLE pending_pairings (pairing_id TEXT PRIMARY KEY);
            CREATE TABLE auth_sessions (id TEXT PRIMARY KEY);
            CREATE TABLE phone_approval_tokens (id TEXT PRIMARY KEY);
            CREATE TABLE password_reset_tokens (id TEXT PRIMARY KEY,
                used INTEGER);
            CREATE TABLE agent_approvals (id TEXT PRIMARY KEY,
                status TEXT, decided_at TEXT);
            CREATE TABLE hook_approvals (id TEXT PRIMARY KEY, status TEXT);
            CREATE TABLE tool_permissions (id TEXT PRIMARY KEY, choice TEXT);
            CREATE TABLE custom_agents (id TEXT PRIMARY KEY,
                approval_policy TEXT, mcp_enabled INTEGER,
                share_token TEXT, share_visibility TEXT);
            CREATE TABLE mcp_servers (id TEXT PRIMARY KEY, enabled INTEGER);
            CREATE TABLE openapi_tool_servers (id TEXT PRIMARY KEY,
                enabled INTEGER);
        """)
        if populated:
            conn.execute("INSERT INTO users VALUES ('u1')")
            conn.execute("INSERT INTO chats VALUES ('c1')")
        if authority:
            conn.executescript("""
                INSERT INTO workflows VALUES ('w1',1,'soon','tok','sec');
                INSERT INTO automations VALUES ('a1',1,'soon','run','now');
                INSERT INTO personal_api_tokens VALUES ('p1',NULL);
                INSERT INTO paired_devices VALUES ('d1',NULL);
                INSERT INTO pending_pairings VALUES ('pp1');
                INSERT INTO auth_sessions VALUES ('s1');
                INSERT INTO phone_approval_tokens VALUES ('ph1');
                INSERT INTO password_reset_tokens VALUES ('pr1',0);
                INSERT INTO agent_approvals VALUES ('aa1','pending',NULL);
                INSERT INTO hook_approvals VALUES ('ha1','pending');
                INSERT INTO tool_permissions VALUES ('tp1','allow_always');
                INSERT INTO custom_agents VALUES
                    ('ag1','automatic',1,'share','link');
                INSERT INTO mcp_servers VALUES ('m1',1);
                INSERT INTO openapi_tool_servers VALUES ('o1',1);
            """)
    conn.close()
    return path


def _scalar(path: Path, sql: str):
    conn = sqlite3.connect(str(path))
    try:
        return conn.execute(sql).fetchone()[0]
    finally:
        conn.close()


def _layout(tmp_path: Path, home: str) -> Path:
    return tmp_path / home / "history" / "sangam.db"


# --- data-home resolver ----------------------------------------------------

def test_sqlite_path_and_sibling_layouts(tmp_path):
    assert sqlite_path_from_url(
        "sqlite+aiosqlite:////tmp/x/history/sangam.db") == \
        Path("/tmp/x/history/sangam.db")
    assert sqlite_path_from_url("sqlite+aiosqlite://") is None
    assert sqlite_path_from_url("postgresql://h/db") is None
    source = _layout(tmp_path, "mainfiles")
    assert sibling_db_path(source) == _layout(tmp_path, "SangamData")
    assert sibling_db_path(_layout(tmp_path, "SangamData")) == source
    assert sibling_db_path(tmp_path / "elsewhere" / "sangam.db") is None


def test_mode_switch_adopts_sibling_and_quarantines(tmp_path):
    # Owner used source mode; frozen desktop opens SangamData empty.
    source = _make_db(_layout(tmp_path, "mainfiles"))
    chosen = _layout(tmp_path, "SangamData")
    report = reconcile_data_home(chosen)
    assert report["status"] == "adopted"
    assert "does not open empty" in report["warning"]
    assert db_population(chosen)["populated"]
    # Original untouched, authority not revived in the copy.
    assert _scalar(source, "SELECT enabled FROM workflows") == 1
    assert _scalar(chosen, "SELECT enabled FROM workflows") == 0
    assert _scalar(chosen, "SELECT webhook_token FROM workflows") is None
    assert _scalar(chosen,
                   "SELECT revoked_at FROM personal_api_tokens") is not None
    assert _scalar(chosen, "SELECT COUNT(*) FROM auth_sessions") == 0
    assert (chosen.parent / "DATA_HOME_NOTICE.txt").is_file()
    # Second start: identity matches, but both homes now populated
    # (original + adopted copy) -> honest split-brain warning.
    again = reconcile_data_home(chosen)
    assert again["status"] == "split_brain"
    assert "BOTH folders" in again["warning"]


def test_split_brain_warns_and_merges_nothing(tmp_path):
    chosen = _make_db(_layout(tmp_path, "mainfiles"))
    sibling = _make_db(_layout(tmp_path, "SangamData"))
    report = reconcile_data_home(chosen)
    assert report["status"] == "split_brain"
    assert "not changed or merged" in report["warning"]
    # Neither side quarantined/merged by the warning alone.
    assert _scalar(chosen, "SELECT enabled FROM workflows") == 1
    assert _scalar(sibling, "SELECT enabled FROM workflows") == 1


def test_swapped_database_quarantined_with_snapshot(tmp_path):
    chosen = _make_db(_layout(tmp_path, "SangamData"))
    first = reconcile_data_home(chosen)  # upgrade: record identity
    assert first["status"] == "ok"
    assert _scalar(chosen, "SELECT enabled FROM workflows") == 1
    # Owner restores an old backup file over the live database.
    backup = _make_db(tmp_path / "backup.db")
    chosen.write_bytes(backup.read_bytes())
    report = reconcile_data_home(chosen)
    assert report["status"] == "restore_quarantined"
    assert report["snapshot"] and Path(report["snapshot"]).is_file()
    assert _scalar(chosen, "SELECT enabled FROM workflows") == 0
    assert _scalar(chosen, "SELECT enabled FROM automations") == 0
    assert _scalar(chosen,
                   "SELECT choice FROM tool_permissions") == "ask"
    assert _scalar(chosen, "SELECT approval_policy FROM custom_agents") \
        == "default"
    assert "did not come back live" in report["warning"] or \
        "not allowed back live" in report["warning"]
    # Next start is clean (identity re-recorded after quarantine).
    assert reconcile_data_home(chosen)["status"] == "ok"


def test_fresh_and_custom_homes_left_alone(tmp_path):
    fresh = _layout(tmp_path, "mainfiles")
    assert reconcile_data_home(fresh)["status"] == "fresh"
    assert not fresh.exists()  # reconcile never creates an empty DB
    custom = _make_db(tmp_path / "custom" / "my.db")
    assert reconcile_data_home(custom)["status"] == "custom"
    assert _scalar(custom, "SELECT enabled FROM workflows") == 1


def test_quarantine_counts_and_plain_summary(tmp_path):
    db = _make_db(tmp_path / "q.db")
    counts = quarantine_authority_db(db)
    assert counts["workflows_off"] == 1
    assert counts["personal_api_tokens_revoked"] == 1
    assert counts["paired_devices_revoked"] == 1
    assert counts["agent_approvals_expired"] == 1
    summary = plain_quarantine_summary(counts)
    assert "did not come back live" in summary
    # Idempotent: second pass changes nothing.
    assert quarantine_authority_db(db) == {}


def test_quarantine_old_backup_missing_tables(tmp_path):
    db = tmp_path / "old.db"
    conn = sqlite3.connect(str(db))
    with conn:
        conn.execute("CREATE TABLE workflows (id TEXT, enabled INTEGER)")
        conn.execute("INSERT INTO workflows VALUES ('w', 1)")
    conn.close()
    counts = quarantine_authority_db(db)  # no next_run column: skipped
    assert counts == {}


# --- same-chat turn claim ----------------------------------------------------

def test_chat_turn_claim_atomic_and_duplicate_intent():
    claims = concurrency.ChatTurnClaims()
    first = claims.try_claim("u1", "chat1", "intent-1")
    assert first is not None
    # Concurrent second send in same chat (any intent) refused.
    assert claims.try_claim("u1", "chat1", "intent-2") is None
    # Same intent in another/new chat refused while in flight.
    assert claims.try_claim("u1", "chat2", "intent-1") is None
    assert claims.try_claim("u1", None, "intent-1") is None
    # Different chat + intent, and different user, still work.
    assert claims.try_claim("u1", "chat2", "intent-3") is not None
    assert claims.try_claim("u2", "chat1", "intent-1") is not None
    # Failed turn frees the retry completely.
    claims.release(first, completed=False)
    retry = claims.try_claim("u1", "chat1", "intent-1")
    assert retry is not None
    # Completed turn: immediate replay of same intent refused,
    # a genuinely new message in the chat is allowed.
    claims.release(retry, completed=True)
    assert claims.try_claim("u1", "chat1", "intent-1") is None
    assert claims.try_claim("u1", "chat1", "intent-9") is not None
    # Double release is a no-op and cannot free another holder.
    claims.release(retry, completed=True)
    assert claims.try_claim("u1", "chat1", "intent-10") is None


def test_chat_turn_claim_concurrent_threads_one_winner():
    import threading
    claims = concurrency.ChatTurnClaims()
    results: list = []
    barrier = threading.Barrier(8)

    def attempt(n):
        barrier.wait()
        results.append(claims.try_claim("u1", "chat1", f"intent-{n}"))

    threads = [threading.Thread(target=attempt, args=(n,))
               for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(r is not None for r in results) == 1


def test_busy_error_is_plain_and_keeps_draft_words():
    error = concurrency.chat_turn_busy_error()
    assert error.status_code == 409
    assert "not sent twice" in error.detail
    assert "kept" in error.detail


# --- undo restore quarantine (black-box over the journal restorers) ---------

def test_undo_workflow_send_reenable_quarantined():
    """Undoing a turn-off / edit of a send workflow comes back OFF."""
    import json as _json

    from backend.undo_journal import _restore_workflow

    send_def = _json.dumps({"nodes": [{"id": "m", "type": "email",
        "config": {"to": "a@example.com", "mode": "send"}}],
        "edges": []})

    class _Wf:
        id = "wf1"
        user_id = "u1"
        name = "Mailer"
        definition_json = send_def
        trigger = "daily"
        enabled = False
        next_run = None
        version = 1
        updated_at = None

    class _Db:
        def __init__(self, wf): self.wf = wf
        async def get(self, _model, _id): return self.wf
        async def flush(self): pass

    wf = _Wf()
    message = asyncio.run(_restore_workflow(_Db(wf), "u1", {
        "mode": "enabled", "after_enabled": False,
        "workflow": {"id": "wf1", "enabled": True}}))
    assert wf.enabled is False
    assert "turned off" in message and "send steps" in message
