"""FIX19-E2E pins: customer E2E round 19.

Evidence: tests/e2e/probe_fix19_e2e.py (real server + Chromium +
real qwen2.5:0.5b mini model, journeys J01-J17) and
docs/planning/fix19/FIX19-E2E.md.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import asyncio

    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/fix19.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="fix19_e2e_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _instant(client, headers, text):
    resp = client.post("/api/voice/instant-command",
                       headers=headers, json={"text": text})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_instant_note_undo_survives_without_session_handle(
        tmp_path, monkeypatch):
    """J09 defect: instant note said "Say undo to remove it" but
    the undo handle lived only in frontend session memory and no
    journal entry existed — after a reload / by voice / via API,
    "undo" removed nothing and the note stayed."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    body = _instant(client, headers, "note: undo me fix19")
    assert body["handled"] is True
    assert body["undo_action"]["journal_id"]

    entries = client.get("/api/undo", headers=headers).json()["entries"]
    assert len(entries) == 1
    assert "undo me fix19" in entries[0]["label"]

    # Say undo with no frontend session handle.
    body = _instant(client, headers, "undo")
    assert "Undone" in body["message"]
    notes = client.get("/api/quick-notes", headers=headers).json()
    rows = notes if isinstance(notes, list) else notes.get("notes", [])
    assert not any("undo me fix19" in str(n) for n in rows)

    # Exactly once: a second undo is an honest plain answer.
    body = _instant(client, headers, "undo")
    assert "nothing" in body["message"].lower()


def test_instant_reminder_journaled_and_say_undo_removes(
        tmp_path, monkeypatch):
    """J09 defect, reminder leg: same session-only undo handle."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    body = _instant(client, headers,
                    "remind me to call home in 2 hours")
    assert body["handled"] is True
    assert body["undo_action"]["journal_id"]
    entry_id = body["undo_action"]["id"]

    body = _instant(client, headers, "undo that")
    assert "Undone" in body["message"]
    resp = client.get("/api/life/entries", headers=headers)
    assert entry_id not in resp.text


def test_get_db_close_survives_client_disconnect_cancel(
        tmp_path, monkeypatch):
    """J17 defect: client disconnect mid-request cancelled the
    session close, SQLAlchemy terminated the pooled aiosqlite
    connection and printed a traceback in the owner's console."""
    import asyncio

    _api_client(tmp_path, monkeypatch)
    from backend.database import get_db
    from sqlalchemy import text

    async def run():
        agen = get_db()
        session = await agen.__anext__()
        await session.execute(text("SELECT 1"))
        assert session.in_transaction()
        close = asyncio.ensure_future(agen.aclose())
        await asyncio.sleep(0)
        close.cancel()
        await asyncio.gather(close, return_exceptions=True)
        for _ in range(50):
            if not session.in_transaction():
                break
            await asyncio.sleep(0.1)
        return session.in_transaction()

    assert asyncio.run(run()) is False


def test_instant_undo_nothing_pending_is_plain(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    body = _instant(client, headers, "undo")
    assert body["handled"] is True
    assert "nothing" in body["message"].lower()
