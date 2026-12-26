"""P3-74 (#55) — multi-channel notifications, scheduled backups with
restore verification, failure hygiene, ops resource strip.

Channel delivery is verified against stub transports only (no real
Telegram/Discord/Slack/email credentials exist here, and none is
claimed). Backup round-trip: snapshot -> restore into scratch -> rows
match, plus tamper detection.
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from sqlalchemy import select

DISCORD_HOOK = "https://discord.example.com/api/webhooks/123/secret-token-abcdef"
TELEGRAM_TOKEN = "123456:telegram-bot-token-abcdef"


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chromadb"))
    (tmp_path / "chromadb").mkdir(exist_ok=True)
    (tmp_path / "chromadb" / "index.bin").write_bytes(b"fixture-index")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="p374_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username="p374_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        row = (await db.execute(
            select(User).where(User.username == username))).scalars().first()
        return row.id


class _StubTransport:
    def __init__(self, status=200):
        self.calls = []
        self.status = status

    async def __call__(self, url, json_body):
        self.calls.append({"url": url, "json": json_body})
        return self.status, '{"ok": true}'


def _stub_channels(monkeypatch, transport):
    import backend.notify_channels as mod

    monkeypatch.setattr(mod, "_http_post", transport)


def _put_channel(client, h, channel, payload):
    r = client.put(f"/api/notifications/channels/{channel}", json=payload, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------------------
# Backup round-trip (unit)
# ---------------------------------------------------------------------------

def _seed_db(path: Path):
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE chats (id TEXT PRIMARY KEY, title TEXT)")
    conn.executemany("INSERT INTO chats VALUES (?, ?)",
                     [("c1", "one"), ("c2", "two"), ("c3", "three")])
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")
    conn.execute("INSERT INTO notes VALUES (1, 'hello')")
    conn.commit()
    conn.close()


def test_backup_round_trip_restore_rows_match(tmp_path):
    from backend.backup_jobs import create_backup, verify_backup_folder

    db = tmp_path / "live.db"
    _seed_db(db)
    chroma = tmp_path / "chromadb"
    chroma.mkdir()
    (chroma / "seg.bin").write_bytes(b"vector-bytes")
    dest = tmp_path / "backups"
    result = create_backup(destination=dest, retention=7, verify=True,
                           db_path=db, chroma_dir=chroma)
    assert result["ok"] is True and result["verified"] is True
    folder = Path(result["path"])
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["sangam_backup"] == 1
    assert manifest["database"]["table_counts"] == {"chats": 3, "notes": 1}
    # Restore proof independently: open the snapshot, rows match source.
    conn = sqlite3.connect(str(folder / "sangam.db"))
    rows = conn.execute("SELECT id, title FROM chats ORDER BY id").fetchall()
    conn.close()
    assert rows == [("c1", "one"), ("c2", "two"), ("c3", "three")]
    assert (folder / "chromadb" / "seg.bin").read_bytes() == b"vector-bytes"
    # Source untouched (copy, never move).
    assert db.is_file() and (chroma / "seg.bin").is_file()
    ok, detail = verify_backup_folder(folder)
    assert ok is True and "Restore verified" in detail


def test_backup_verify_detects_tampering(tmp_path):
    from backend.backup_jobs import create_backup, verify_backup_folder

    db = tmp_path / "live.db"
    _seed_db(db)
    result = create_backup(destination=tmp_path / "b", db_path=db,
                           chroma_dir=tmp_path / "absent-chroma")
    assert result["ok"] is True
    assert result["chromadb_present"] is False  # absent recorded honestly
    folder = Path(result["path"])
    conn = sqlite3.connect(str(folder / "sangam.db"))
    conn.execute("DELETE FROM chats WHERE id='c1'")
    conn.commit()
    conn.close()
    ok, detail = verify_backup_folder(folder)
    assert ok is False
    # P51B120-D: plain verify words, no hash/row-count jargon.
    assert "has changed since the backup" in detail \
        or "does not match its backup record" in detail


def test_backup_retention_prunes_only_marked_folders(tmp_path):
    from backend.backup_jobs import create_backup

    db = tmp_path / "live.db"
    _seed_db(db)
    dest = tmp_path / "backups"
    dest.mkdir()
    keep_me = dest / "sangam-backup-19990101-000000-deadbeef"
    keep_me.mkdir()
    (keep_me / "precious.txt").write_text("not a real backup", encoding="utf-8")
    other = dest / "family-photos"
    other.mkdir()
    for _ in range(3):
        result = create_backup(destination=dest, retention=2, db_path=db,
                               chroma_dir=tmp_path / "nope")
        assert result["ok"] is True
    marked = [p for p in dest.iterdir()
              if p.name.startswith("sangam-backup-") and (p / "manifest.json").exists()]
    assert len(marked) == 2  # retention enforced
    assert (keep_me / "precious.txt").is_file()  # unmarked: never pruned
    assert other.is_dir()


def test_backup_destination_inside_chroma_refused(tmp_path):
    import pytest
    from backend.backup_jobs import create_backup, validate_backup_config

    db = tmp_path / "live.db"
    _seed_db(db)
    chroma = tmp_path / "chromadb"
    chroma.mkdir()
    with pytest.raises(ValueError, match="search index"):  # P51B120-D plain
        create_backup(destination=chroma / "backups", db_path=db, chroma_dir=chroma)
    assert validate_backup_config({"retention": 0}) is not None
    assert validate_backup_config({"retention": 101}) is not None
    assert validate_backup_config({"verify": "yes"}) is not None
    assert validate_backup_config({"retention": 7, "verify": True}) is None


# ---------------------------------------------------------------------------
# Channels: config, masking, validation, stub delivery
# ---------------------------------------------------------------------------

def test_channel_config_masking_and_validation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    listed = client.get("/api/notifications/channels", headers=h).json()["channels"]
    assert [c["channel"] for c in listed] == ["telegram", "discord", "slack", "email", "ntfy", "webhook"]  # P7 ntfy + P8-EXT-1 webhook
    assert all(c["configured"] is False for c in listed)
    assert all(not any(c["events"].values()) for c in listed)  # OFF by default
    assert set(listed[0]["event_groups"]) == {"runs", "backups", "scheduled_tasks", "system"}

    data = _put_channel(client, h, "discord", {
        "secret": DISCORD_HOOK, "events": {"backup_failed": True}})
    assert data["configured"] is True
    assert data["events"]["backup_failed"] is True
    assert data["events"]["run_finished"] is False
    assert DISCORD_HOOK not in json.dumps(data)
    assert "secret-token-abcdef" not in client.get(
        "/api/notifications/channels/discord", headers=h).text

    # Validation: bad webhook, unknown event, unknown channel, telegram
    # api_base redirect, email shape.
    r = client.put("/api/notifications/channels/slack",
                   json={"secret": "ftp://hooks.example.com/x"}, headers=h)
    assert r.status_code == 422, r.text
    r = client.put("/api/notifications/channels/discord",
                   json={"events": {"carrier_pigeon": True}}, headers=h)
    assert r.status_code == 422, r.text
    r = client.put("/api/notifications/channels/pushover",
                   json={"secret": "x"}, headers=h)
    assert r.status_code == 404, r.text
    r = client.put("/api/notifications/channels/telegram", json={
        "target": "123", "secret": TELEGRAM_TOKEN,
        "config": {"api_base": "https://evil.example.com"}}, headers=h)
    # P51B127-A: plain words, no "loopback" jargon.
    assert r.status_code == 422 and "this computer" in r.text
    r = client.put("/api/notifications/channels/email", json={
        "target": "not-an-email", "secret": "pw",
        "config": {"host": "smtp.example.com"}}, headers=h)
    assert r.status_code == 422, r.text
    # Missing secret on create.
    r = client.put("/api/notifications/channels/telegram",
                   json={"target": "123"}, headers=h)
    assert r.status_code == 422, r.text


def test_channel_test_actions_via_stubs(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    stub = _StubTransport(status=200)
    _stub_channels(monkeypatch, stub)
    _put_channel(client, h, "telegram", {
        "target": "424242", "secret": TELEGRAM_TOKEN,
        "config": {"api_base": "http://127.0.0.1:9"}, "events": {}})
    _put_channel(client, h, "discord", {"secret": DISCORD_HOOK, "events": {}})
    _put_channel(client, h, "slack", {
        "secret": "https://hooks.slack.example.com/services/T/B/xyz", "events": {}})

    for channel in ("telegram", "discord", "slack"):
        r = client.post(f"/api/notifications/channels/{channel}/test", json={}, headers=h)
        assert r.status_code == 200 and r.json()["ok"] is True, r.text
    urls = [c["url"] for c in stub.calls]
    assert urls[0] == f"http://127.0.0.1:9/bot{TELEGRAM_TOKEN}/sendMessage"
    assert stub.calls[0]["json"]["chat_id"] == 424242
    assert urls[1] == DISCORD_HOOK and "content" in stub.calls[1]["json"]
    assert "text" in stub.calls[2]["json"]
    deliveries = client.get(
        "/api/notifications/channels/discord/deliveries", headers=h).json()["deliveries"]
    assert deliveries[0]["status"] == "sent" and deliveries[0]["event_type"] == "test"
    assert DISCORD_HOOK not in json.dumps(deliveries)

    # Email via injected SMTP sender (no real mail claimed).
    sent = []
    import backend.notify_channels as mod
    monkeypatch.setattr(mod, "_smtp_send",
                        lambda cfg, _secret, target, title, _body: sent.append(
                            (cfg, target, title)))
    _put_channel(client, h, "email", {
        "target": "me@example.com", "secret": "smtp-password-123",
        "config": {"host": "smtp.example.com", "port": 587,
                   "from": "sangam@example.com"}, "events": {}})
    r = client.post("/api/notifications/channels/email/test", json={}, headers=h)
    assert r.json()["ok"] is True, r.text
    assert sent and sent[0][1] == "me@example.com"
    assert "smtp-password-123" not in client.get(
        "/api/notifications/channels/email", headers=h).text


def test_channel_auto_disable_after_3_failures_and_reenable(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    stub = _StubTransport(status=500)
    _stub_channels(monkeypatch, stub)
    _put_channel(client, h, "discord", {
        "secret": DISCORD_HOOK, "events": {"run_failed": True}})
    for _ in range(3):
        r = client.post("/api/notifications/channels/discord/test", json={}, headers=h)
        assert r.json()["ok"] is False
    data = client.get("/api/notifications/channels/discord", headers=h).json()
    assert data["auto_disabled"] is True
    assert data["consecutive_failures"] == 3
    assert "Auto-disabled" in data["disabled_reason"]

    # Dispatch skips an auto-disabled channel (no new attempt).
    uid = asyncio.run(_user_id())

    async def _record():
        from backend.database import AsyncSessionLocal
        from backend.notifications import record_notification

        async with AsyncSessionLocal() as db:
            await record_notification(
                db, user_id=uid, dedup_key="wf-fail-1", kind="workflow_failed",
                title="Workflow failed", body="boom",
                source_type="workflow", source_id="wf-1")
            await db.commit()

    calls_before = len(stub.calls)
    asyncio.run(_record())
    assert len(stub.calls) == calls_before

    # Saving settings re-enables; a successful test resets the counter.
    _put_channel(client, h, "discord", {"events": {"run_failed": True}})
    data = client.get("/api/notifications/channels/discord", headers=h).json()
    assert data["auto_disabled"] is False and data["consecutive_failures"] == 0
    stub.status = 200
    r = client.post("/api/notifications/channels/discord/test", json={}, headers=h)
    assert r.json()["ok"] is True


def test_gotify_new_event_toggles_and_hygiene(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    import backend.gotify as gotify_mod

    stub = _StubTransport(status=500)
    monkeypatch.setattr(gotify_mod, "_http_post", stub)
    r = client.put("/api/notifications/gotify", json={
        "server_url": "https://gotify.example.com", "token": "tok-abcdefghij",
        "events": {"backup_failed": True, "system_alert": True}}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["events"]["backup_failed"] is True
    assert set(r.json()["event_groups"]) == {"runs", "backups", "scheduled_tasks", "system"}
    for _ in range(3):
        assert client.post("/api/notifications/gotify/test", json={},
                           headers=h).json()["ok"] is False
    data = client.get("/api/notifications/gotify", headers=h).json()
    assert data["auto_disabled"] is True and data["consecutive_failures"] == 3


# ---------------------------------------------------------------------------
# Dispatch: backup events, suppression, task auto-disable
# ---------------------------------------------------------------------------

def test_manual_backup_api_and_backup_event_dispatch(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    stub = _StubTransport(status=200)
    _stub_channels(monkeypatch, stub)
    _put_channel(client, h, "discord", {
        "secret": DISCORD_HOOK, "events": {"backup_succeeded": True}})
    dest = tmp_path / "my-backups"
    r = client.post("/api/backups/run", json={
        "destination": str(dest), "retention": 5, "verify": True}, headers=h)
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["ok"] is True and result["verified"] is True
    assert Path(result["path"]).is_dir()
    # Backup success event delivered to the toggled channel only.
    assert len(stub.calls) == 1
    assert "Backup succeeded" in stub.calls[0]["json"]["content"]
    listed = client.get("/api/backups", headers=h).json()["backups"]
    assert listed[0]["id"] == result["id"] and listed[0]["verified"] is True
    r = client.post(f"/api/backups/{result['id']}/verify", json={}, headers=h)
    assert r.json()["ok"] is True and "Restore verified" in r.json()["detail"]
    r = client.post("/api/backups/run", json={"retention": 0}, headers=h)
    assert r.status_code == 422, r.text


def test_backup_automation_action_runs_and_notifies(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    stub = _StubTransport(status=200)
    _stub_channels(monkeypatch, stub)
    _put_channel(client, h, "slack", {
        "secret": "https://hooks.slack.example.com/services/T/B/xyz",
        "events": {"backup_succeeded": True, "scheduled_task_done": False}})
    dest = tmp_path / "scheduled-backups"
    r = client.post("/api/automations", json={
        "name": "Nightly backup", "trigger": "daily", "action": "backup",
        "config": {"destination": str(dest), "retention": 3, "verify": True},
        "enabled": True}, headers=h)
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]
    r = client.post(f"/api/automations/{auto_id}/run", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True and r.json()["verified"] is True
    # Exactly one external delivery, as the backup event (no double-send
    # as scheduled_task_done).
    assert len(stub.calls) == 1
    assert "finished" in stub.calls[0]["json"]["text"]
    backups = client.get("/api/backups", headers=h).json()["backups"]
    assert backups[0]["automation_id"] == auto_id
    # Invalid backup config rejected at creation.
    r = client.post("/api/automations", json={
        "name": "Bad backup", "trigger": "daily", "action": "backup",
        "config": {"retention": 999}, "enabled": True}, headers=h)
    assert r.status_code == 422, r.text


def _make_failing_automation(client, h, name="flaky"):
    r = client.post("/api/automations", json={
        "name": name, "trigger": "daily", "action": "agent",
        "config": {"task": "do it", "model": "ollama::fixture-model"},
        "enabled": True}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _boom_patch():
    async def _boom(*args, **kwargs):
        raise RuntimeError("boom from fixture agent")
        yield

    return patch("backend.code_agent.run_agent", _boom)


def test_repeat_failure_notifications_suppressed(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    stub = _StubTransport(status=200)
    _stub_channels(monkeypatch, stub)
    _put_channel(client, h, "discord", {
        "secret": DISCORD_HOOK, "events": {"scheduled_task_done": True}})
    auto_id = _make_failing_automation(client, h)
    with _boom_patch():
        assert client.post(f"/api/automations/{auto_id}/run", headers=h).status_code == 200  # recorded failure, P40-LOCAL-MODEL
        assert client.post(f"/api/automations/{auto_id}/run", headers=h).status_code == 200  # recorded failure, P40-LOCAL-MODEL
        assert client.post(f"/api/automations/{auto_id}/run", headers=h).status_code == 200  # recorded failure, P40-LOCAL-MODEL
    # First failure alerts externally; repeats are in-app only.
    assert len(stub.calls) == 1
    notes = client.get("/api/notifications", headers=h).json()["notifications"]
    failures = [n for n in notes if n["kind"] == "automation_failed"]
    assert len(failures) == 3  # in-app record never suppressed


def test_scheduled_task_auto_disabled_after_10_old_failures(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_failing_automation(client, h, name="chronic")
    uid = asyncio.run(_user_id())

    async def _seed_failures(count, age_hours):
        from backend.database import AsyncSessionLocal
        from backend.models import Notification

        async with AsyncSessionLocal() as db:
            for i in range(count):
                db.add(Notification(
                    user_id=uid, dedup_key=f"seed-fail-{age_hours}-{i}",
                    kind="automation_failed", title="Automation chronic failed",
                    body="boom", source_type="automation", source_id=auto_id,
                    created_at=datetime.now(UTC) - timedelta(hours=age_hours - i)))
            await db.commit()

    # 9 prior failures, oldest 30h old; the 10th (now) trips the rule.
    asyncio.run(_seed_failures(9, 30))
    with _boom_patch():
        assert client.post(f"/api/automations/{auto_id}/run", headers=h).status_code == 200  # recorded failure, P40-LOCAL-MODEL
    auto = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert auto["enabled"] is False
    notes = client.get("/api/notifications", headers=h).json()["notifications"]
    alerts = [n for n in notes if n["kind"] == "system_alert"]
    assert len(alerts) == 1 and "switched off after repeated failures" in alerts[0]["title"]


def test_task_not_auto_disabled_when_failures_are_recent(tmp_path, monkeypatch):
    from backend.notify_channels import should_auto_disable_task

    now = datetime.now(UTC)
    assert should_auto_disable_task(10, now - timedelta(hours=25), now) is True
    assert should_auto_disable_task(10, now - timedelta(hours=2), now) is False
    assert should_auto_disable_task(9, now - timedelta(hours=100), now) is False
    assert should_auto_disable_task(10, None, now) is False


def test_ops_resources_shape(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.get("/api/ops/resources", headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["health"]["status"] == "ok"
    assert data["cpu"]["cores"] >= 1
    assert data["disk"]["total_bytes"] > 0
    assert data["disk"]["free_bytes"] >= 0
    assert "used_percent" in data["memory"]
