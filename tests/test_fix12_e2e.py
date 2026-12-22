"""FIX12-E2E pins: customer E2E round 12 (chat/voice/Jarvis).

Evidence: tests/e2e/probe_fix12_e2e.py (real server + Chromium +
real qwen2.5:0.5b, journeys G01-G24) and
docs/planning/fix12/FIX12-E2E.md.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/e2e12.db")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    r = client.post("/api/auth/register",
                    json={"username": "demo12",
                          "password": "Demo-Password-123"})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


def test_spoken_arithmetic_and_date_instant():
    """G09 defect: voice-natural sums ("what is 15% of 200",
    "7 times 8", "100 divided by 4", "1,000 plus 500") and
    "what day is today" fell through to the model, so a no-model
    user got no answer. They are exact instant calculations now;
    non-arithmetic still falls through."""
    from backend.instant_commands import parse_instant_command as parse

    assert parse("what is 15% of 200") == {
        "command": "calculate", "expression": "(15/100)*200"}
    assert parse("calculate 15 percent of 200")["command"] == "calculate"
    assert parse("what's 20% of 5,000")["expression"] == "(20/100)*5000"
    assert parse("calculate 1,000 plus 500")["expression"] == "1000 + 500"
    assert parse("what is 7 times 8")["expression"] == "(7)*(8)"  # P51B89-A parenthesised form
    assert parse("what is 100 divided by 4")["expression"] == "100 / 4"
    assert parse("calculate 2 to the power 10")["expression"] == "2 ** 10"
    assert parse("what day is today") == {"command": "date"}
    assert parse("date please") == {"command": "date"}
    # Never hijack ordinary chat.
    assert parse("what is the meaning of life") is None
    assert parse("what is 15% of the budget") is None
    assert parse("tell me a story about a king") is None


def test_instant_note_double_send_stores_once(tmp_path, monkeypatch):
    """G10: same idempotency key double-send stores one note."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    payload = {"text": "note: fix12 idempotent note",
               "idempotency_key": "fix12-pin-note-1"}
    for _ in range(2):
        r = client.post("/api/voice/instant-command", headers=h,
                        json=payload)
        assert r.status_code == 200, r.text
        assert r.json()["handled"] is True
    notes = client.get("/api/quick-notes?q=fix12", headers=h).json()
    rows = notes.get("notes") or notes.get("items") or []
    assert sum(1 for row in rows
               if "fix12 idempotent note" in str(row)) == 1


def test_project_share_snapshot_revoke(tmp_path, monkeypatch):
    """G06: reviewed snapshot publishes, later messages do not leak
    into it, revoke kills the public link."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    proj = client.post("/api/projects", headers=h,
                       json={"name": "Fix12 project"})
    assert proj.status_code in (200, 201), proj.text
    pid = proj.json().get("id") or proj.json()["project"]["id"]
    chat = client.post("/api/chats", headers=h, json={
        "title": "Shared fix12", "model": "ollama:test",
        "project_id": pid})
    assert chat.status_code in (200, 201), chat.text
    cid = chat.json()["id"]
    client.post(f"/api/chats/{cid}/append-exchange", headers=h, json={
        "question": "Shared question fix12", "answer": "Shared answer.",
        "model": "ollama:test"})
    preview = client.get(f"/api/chats/{cid}/share?preview=true",
                         headers=h)
    assert preview.status_code == 200, preview.text
    pub = client.put(f"/api/chats/{cid}/share", headers=h, json={
        "confirmed": True, "revision": preview.json()["revision"]})
    assert pub.status_code == 200, pub.text
    share = pub.json()["share"]
    from fastapi.testclient import TestClient
    guest = TestClient(client.app)  # public reader: no account/cookies
    read = guest.post("/api/chats/shared", content=share["token"],
                       headers={"Content-Type": "text/plain"})
    assert read.status_code == 200 and "fix12" in read.text
    client.post(f"/api/chats/{cid}/append-exchange", headers=h, json={
        "question": "Later secret fix12", "answer": "later",
        "model": "ollama:test"})
    read2 = guest.post("/api/chats/shared", content=share["token"],
                        headers={"Content-Type": "text/plain"})
    assert "Later secret" not in read2.text
    revoke = client.delete(
        f"/api/chats/{cid}/share?expected={share['id']}", headers=h)
    assert revoke.status_code == 200, revoke.text
    gone = guest.post("/api/chats/shared", content=share["token"],
                       headers={"Content-Type": "text/plain"})
    assert gone.status_code in (404, 410)
