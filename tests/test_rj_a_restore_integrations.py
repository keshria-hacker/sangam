"""RJ-A pins: restore quarantine for integration rows with credentials.

Defect reproduced first with a scratch restored database: every
integration row below came back live (enabled, toggles on, public
link unrevoked) and the plain summary falsely said nothing needed
switching off. A copied backup could therefore post to Slack/
GitHub/a webhook, send notifications, sync email/calendar/repo
(with remote deletes), export telemetry, spend through a provider
key and serve a public page/embed — with no fresh owner action.

Fix: switch those rows off (notification channels via the
existing auto-disable + plain reason Settings already shows),
revoke published-page links, keep every row and its encrypted
credential for deliberate re-enable, and name each kind plainly
in the restore summary. Already-off rows are not counted.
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

_ENABLED_TABLES = (
    "automation_integrations", "email_accounts", "caldav_accounts",
    "calendar_subscriptions", "watched_folders", "telemetry_configs",
    "provider_keys", "embed_widgets",
)


def _make_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE automation_integrations (id TEXT, type TEXT,
            target TEXT, secret_encrypted BLOB, enabled INTEGER);
        CREATE TABLE notify_channels (user_id TEXT, channel TEXT,
            target TEXT, secret_encrypted BLOB, events_json TEXT,
            auto_disabled INTEGER, disabled_reason TEXT);
        CREATE TABLE gotify_channels (user_id TEXT, server_url TEXT,
            token_encrypted BLOB, notify_run_finished INTEGER,
            notify_run_failed INTEGER, auto_disabled INTEGER,
            disabled_reason TEXT);
        CREATE TABLE email_accounts (id TEXT, email_address TEXT,
            password_encrypted BLOB, enabled INTEGER);
        CREATE TABLE caldav_accounts (id TEXT, collection_url TEXT,
            password_encrypted BLOB, enabled INTEGER);
        CREATE TABLE calendar_subscriptions (id TEXT,
            url_encrypted BLOB, enabled INTEGER);
        CREATE TABLE watched_folders (id TEXT, path TEXT,
            token_encrypted BLOB, enabled INTEGER);
        CREATE TABLE telemetry_configs (user_id TEXT, endpoint TEXT,
            secret_encrypted BLOB, enabled INTEGER);
        CREATE TABLE provider_keys (id TEXT, provider_id TEXT,
            api_key_encrypted BLOB, enabled INTEGER);
        CREATE TABLE published_pages (id TEXT, token_hash TEXT,
            revoked_at TEXT);
        CREATE TABLE embed_widgets (id TEXT, key_hash TEXT,
            enabled INTEGER, revoked_at TEXT);
        INSERT INTO automation_integrations
            VALUES ('i1','slack','#reports',x'01',1);
        INSERT INTO automation_integrations
            VALUES ('i2','github','o/r',x'02',0);
        INSERT INTO notify_channels VALUES ('u1','telegram','42',
            x'01','{"run_finished": true}',0,NULL);
        INSERT INTO notify_channels VALUES ('u1','email','a@b.c',
            x'01','{"run_finished": false}',0,NULL);
        INSERT INTO gotify_channels VALUES
            ('u1','https://push.example',x'01',1,0,0,NULL);
        INSERT INTO email_accounts
            VALUES ('e1','a@example.com',x'01',1);
        INSERT INTO caldav_accounts
            VALUES ('c1','https://cal.example',x'01',1);
        INSERT INTO calendar_subscriptions VALUES ('s1',x'01',1);
        INSERT INTO watched_folders VALUES ('w1','owner/repo',x'01',1);
        INSERT INTO telemetry_configs
            VALUES ('u1','https://otel.example',x'01',1);
        INSERT INTO provider_keys VALUES ('p1','openai',x'01',1);
        INSERT INTO published_pages VALUES ('pp1','hash',NULL);
        INSERT INTO published_pages VALUES ('pp2','hash','2026-01-01');
        INSERT INTO embed_widgets VALUES ('ew1','hash',1,NULL);
        """)
    conn.commit()
    conn.close()
    return path


def test_restored_integrations_come_back_off_credentials_kept(tmp_path):
    from backend.restore_quarantine import (
        plain_quarantine_summary,
        quarantine_authority_db,
    )

    db = _make_db(tmp_path / "restored.db")
    counts = quarantine_authority_db(db)
    for table in _ENABLED_TABLES:
        assert counts[f"{table}_off"] == 1, table
    assert counts["notify_channels_off"] == 1  # all-off row not counted
    assert counts["gotify_channels_off"] == 1
    assert counts["published_pages_revoked"] == 1  # pp2 already revoked

    conn = sqlite3.connect(db)
    queries = {
        "automation_integrations": "SELECT enabled FROM automation_integrations",
        "email_accounts": "SELECT enabled FROM email_accounts",
        "caldav_accounts": "SELECT enabled FROM caldav_accounts",
        "calendar_subscriptions": "SELECT enabled FROM calendar_subscriptions",
        "watched_folders": "SELECT enabled FROM watched_folders",
        "telemetry_configs": "SELECT enabled FROM telemetry_configs",
        "provider_keys": "SELECT enabled FROM provider_keys",
        "embed_widgets": "SELECT enabled FROM embed_widgets",
    }
    for table in _ENABLED_TABLES:
        rows = conn.execute(queries[table]).fetchall()
        assert rows and all(row[0] == 0 for row in rows), table
    # Rows and encrypted credentials are kept for re-enable.
    assert conn.execute(
        "SELECT secret_encrypted FROM automation_integrations "
        "WHERE id='i1'").fetchone()[0] == b"\x01"
    assert conn.execute(
        "SELECT api_key_encrypted FROM provider_keys").fetchone()[0] \
        == b"\x01"
    assert conn.execute(
        "SELECT password_encrypted FROM email_accounts").fetchone()[0] \
        == b"\x01"
    # Notification channels: live one auto-disabled with a plain
    # reason; the all-events-off one is untouched.
    live = conn.execute(
        "SELECT auto_disabled, disabled_reason FROM notify_channels "
        "WHERE channel='telegram'").fetchone()
    assert live[0] == 1 and "Switched off after a restore" in live[1]
    assert conn.execute(
        "SELECT auto_disabled, disabled_reason FROM notify_channels "
        "WHERE channel='email'").fetchone() == (0, None)
    gotify = conn.execute(
        "SELECT auto_disabled, disabled_reason FROM gotify_channels"
    ).fetchone()
    assert gotify[0] == 1 and "Switched off after a restore" in gotify[1]
    assert conn.execute(
        "SELECT revoked_at FROM published_pages WHERE id='pp1'"
    ).fetchone()[0] is not None
    conn.close()

    summary = plain_quarantine_summary(counts)
    for words in ("result-posting connection(s) switched off",
                  "email account(s) switched off",
                  "provider connection(s) switched off",
                  "notification channel(s) switched off",
                  "published page link(s) revoked",
                  "Review and turn back on"):
        assert words in summary

    # Idempotent: a second pass changes and counts nothing.
    assert quarantine_authority_db(db) == {}


def test_restore_reason_shows_plainly_in_settings(tmp_path):
    """The stored reason survives the plain-words read path the
    Settings channel cards use, so the owner sees why it is off."""
    from backend.gotify import plain_delivery_error
    from backend.restore_quarantine import quarantine_authority_db

    db = _make_db(tmp_path / "restored.db")
    quarantine_authority_db(db)
    conn = sqlite3.connect(db)
    reason = conn.execute(
        "SELECT disabled_reason FROM gotify_channels").fetchone()[0]
    conn.close()
    assert plain_delivery_error(reason) == reason


def test_old_backup_without_reason_column_still_switches_off(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE notify_channels (user_id TEXT, channel TEXT,
            events_json TEXT, auto_disabled INTEGER);
        CREATE TABLE gotify_channels (user_id TEXT,
            notify_run_finished INTEGER, auto_disabled INTEGER);
        INSERT INTO notify_channels
            VALUES ('u1','telegram','{"run_failed": true}',0);
        INSERT INTO gotify_channels VALUES ('u1',0,0);
        """)
    conn.commit()
    conn.close()
    counts = quarantine_authority_db(db)
    assert counts == {"notify_channels_off": 1}  # gotify toggle was off
    conn = sqlite3.connect(db)
    assert conn.execute(
        "SELECT auto_disabled FROM notify_channels").fetchone()[0] == 1
    conn.close()


def test_backup_hint_tells_the_restore_truth():
    code = (ROOT / "mainfiles/frontend/js/features/settings/sections.js"
            ).read_text(encoding="utf-8")
    assert ("connections that can send, sync or spend come back "
            "switched off") in code
    assert "your saved keys are kept" in code
