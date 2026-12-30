"""RI-D pins: share/export/import + backup/restore plain-words journey.

Defects reproduced in a real browser (desktop + 390px) and via the
API against a scratch server, then fixed:

1. Restore quarantine left public chat/message snapshot links and
   scheduled/webhook run triggers live — a restored backup revived
   a share link the owner may already have revoked, and armed
   triggers with their webhook secret intact.
2. The copied public share link was relative ('/api/chats/shared#…')
   whenever Sangam served its own page, so it opened nowhere for
   the person it was sent to.
3. Revoking a public link from the share dialog could never be
   confirmed: the confirm overlay mounted on <body>, under the
   native modal <dialog> top layer, inert to clicks.
4. The default backup folder ignored the one data home, pointing
   into the program folder under a custom SANGAM_DATA_HOME.
"""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_restore_quarantine_kills_chat_links_and_triggers(tmp_path):
    from backend.restore_quarantine import (
        plain_quarantine_summary,
        quarantine_authority_db,
    )

    db = tmp_path / "restored.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE chat_shares (chat_id TEXT PRIMARY KEY,
            project_id TEXT, owner_id TEXT, nonce TEXT,
            content TEXT, expires_at TEXT);
        CREATE TABLE chat_message_shares (message_id TEXT PRIMARY KEY,
            project_id TEXT, owner_id TEXT, nonce TEXT,
            content TEXT, expires_at TEXT);
        CREATE TABLE run_triggers (id TEXT PRIMARY KEY, user_id TEXT,
            name TEXT, kind TEXT, enabled INTEGER,
            webhook_token_hash TEXT, next_fire_at TEXT);
        CREATE TABLE workflows (id TEXT PRIMARY KEY, enabled INTEGER,
            next_run TEXT, webhook_token TEXT, webhook_secret TEXT);
        INSERT INTO chat_shares VALUES
            ('c1','p1','u1','abc','secret chat','2999-01-01');
        INSERT INTO chat_message_shares VALUES
            ('m1','p1','u1','def','secret msg','2999-01-01');
        INSERT INTO run_triggers VALUES
            ('t1','u1','hook','webhook',1,'hash','2999-01-01');
        INSERT INTO run_triggers VALUES
            ('t2','u1','off','cron',0,NULL,NULL);
        INSERT INTO workflows VALUES ('w1',1,'2999-01-01','tok','sec');
        """)
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db)
    assert counts["chat_shares_deleted"] == 1
    assert counts["chat_message_shares_deleted"] == 1
    assert counts["run_triggers_off"] == 1

    conn = sqlite3.connect(db)
    assert conn.execute(
        "SELECT count(*) FROM chat_shares").fetchone()[0] == 0
    assert conn.execute(
        "SELECT count(*) FROM chat_message_shares").fetchone()[0] == 0
    assert conn.execute(
        "SELECT enabled, webhook_token_hash, next_fire_at "
        "FROM run_triggers WHERE id='t1'").fetchone() == (0, None, None)
    conn.close()

    summary = plain_quarantine_summary(counts)
    assert "public conversation link(s) removed" in summary
    assert "public message link(s) removed" in summary
    assert "trigger(s) switched off" in summary


def test_restore_quarantine_old_backup_without_new_tables(tmp_path):
    """An old backup missing the newer tables still quarantines."""
    from backend.restore_quarantine import quarantine_authority_db

    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE workflows (id TEXT, enabled INTEGER, next_run TEXT)")
    conn.execute("INSERT INTO workflows VALUES ('w1',1,'2999-01-01')")
    conn.commit()
    conn.close()
    assert quarantine_authority_db(db) == {"workflows_off": 1}


def test_public_share_link_is_absolute():
    code = _read("mainfiles/frontend/js/features/sidebar/chat_sharing.js")
    assert "new URL(`${getApiBaseUrl()}/chats/shared#${share.token}`" in code
    assert "window.location.href).href" in code
    # Plain words when this chat cannot have a public link.
    assert "This conversation is not in a project you own" in code


def test_confirm_overlay_mounts_inside_open_modal():
    code = _read("mainfiles/frontend/js/shared/confirm_dialog.js")
    assert "document.querySelector('dialog[open]')" in code
    assert "host.appendChild(overlay)" in code


def test_default_backup_folder_follows_data_home(monkeypatch):
    from backend import backup_jobs
    from backend.config import DATA_HOME

    monkeypatch.delenv("SANGAM_BACKUP_DIR", raising=False)
    assert backup_jobs.default_destination() == (
        DATA_HOME / "history" / "backups")
    monkeypatch.setenv("SANGAM_BACKUP_DIR", "/elsewhere/backups")
    assert backup_jobs.default_destination() == Path("/elsewhere/backups")
