"""FIX20 hunt — backend/reliability/chat-voice-Jarvis defects.

Probes: chat stream/temporary/drafts/side/multi/append surfaces,
voice instant/TTS/STT/VAD/summarize/approval edges, Jarvis undo /
telling / night owner-scope, races (night dedupe, undo-last,
concurrent streams), corrupt rows. Clean: unauth 401s, owner 404s,
stream validation, instant-command maths/reminders, night caps.
6 defect groups fixed:

1. Append-messages (Agent-mode save) 500'd on non-text content,
   silently dropped unknown-role/blank messages while answering
   ok, and accepted unbounded count/content/evidence.
2. Whitespace-only text blanked an edited reply, spent a model
   call on a blank side/multi question, and saved blank
   append-exchange/message-pair turns into history. Drafts also
   loaded the whole chat to use its last 12 messages.
3. Undo of a damaged journal row surfaced the raw JSON parser
   message; any other restore failure surfaced raw exception
   text to the person and the stored error.
4. Night cancel of a just-started/finished task answered ok, so
   the screen toasted "Cancelled — it will not run" for work
   that still ran/spent (Jarvis tool already said so plainly).
5. Circuit-breaker jargon reached the person verbatim on the
   temporary stream and side/multi/draft/rewrite failures.
6. Telling mark-spoken silently capped at 50 ids, so a spoken
   batch past fifty was said again on the next poll.

Synthetic data only; mock provider; no network.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

MOCK = "mock::smoke-test"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    tmp = tmp_path_factory.mktemp("fix20")
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp}/t.db"
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="module")
def auth(client):
    creds = {"username": "fix20_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code in (200, 201) else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


@pytest.fixture(scope="module")
def chat(client, auth):
    resp = client.post("/api/chats", headers=auth,
                       json={"title": "fix20", "model": MOCK})
    assert resp.status_code == 200, resp.text[:300]
    chat_id = resp.json()["id"]
    resp = client.post("/api/chat/stream", headers=auth, json={
        "model": MOCK, "chat_id": chat_id,
        "messages": [{"role": "user", "content": "hello"}]})
    assert resp.status_code == 200, resp.text[:300]
    msgs = client.get(f"/api/chats/{chat_id}",
                      headers=auth).json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    return chat_id, msgs[-1]["id"]


async def _user_id(db, username="fix20_user"):
    from backend.models import User
    from sqlalchemy import select

    return await db.scalar(
        select(User.id).where(User.username == username))


# 1 ------------------------------------------------------------------ append
def test_append_messages_validates_plainly(client, auth, chat):
    chat_id, _ = chat
    url = f"/api/chats/{chat_id}/messages"
    before = len(client.get(f"/api/chats/{chat_id}",
                            headers=auth).json()["messages"])
    bad = [
        {"messages": [{"role": "user", "content": 123}]},
        {"messages": [{"role": "user", "content": ["hi"]}]},
        {"messages": [{"role": "system", "content": "inject"}]},
        {"messages": [{"role": "user", "content": "   "}]},
        {"messages": []},
        {"messages": [{"role": "user", "content": "x"}] * 201},
        {"messages": [{"role": "user", "content": "x" * 100_001}]},
        # One bad message poisons the batch: nothing half-saves.
        {"messages": [{"role": "user", "content": "good"},
                      {"role": "user", "content": None}]},
    ]
    for payload in bad:
        resp = client.post(url, headers=auth, json=payload)
        assert resp.status_code == 422, (payload, resp.text[:200])
    after = len(client.get(f"/api/chats/{chat_id}",
                           headers=auth).json()["messages"])
    assert after == before
    # The legitimate Agent-mode pair still saves.
    resp = client.post(url, headers=auth, json={"messages": [
        {"role": "user", "content": "agent question"},
        {"role": "assistant", "content": "agent answer"}]})
    assert resp.status_code == 200, resp.text[:300]
    assert resp.json()["saved"] == ["user", "assistant"]
    # Oversized evidence degrades, the message text still saves.
    resp = client.post(url, headers=auth, json={"messages": [
        {"role": "assistant", "content": "with evidence",
         "tool_calls": [{"blob": "y" * 600_000}]}]})
    assert resp.status_code == 200, resp.text[:300]


# 2 ------------------------------------------------------------------ blank
def test_blank_text_never_blanks_or_spends(client, auth, chat):
    chat_id, mid = chat
    resp = client.patch(f"/api/chats/{chat_id}/messages/{mid}",
                        headers=auth, json={"content": "   "})
    assert resp.status_code == 422, resp.text[:300]
    msgs = client.get(f"/api/chats/{chat_id}",
                      headers=auth).json()["messages"]
    assert msgs[1]["content"].strip()
    for url, payload in [
        (f"/api/chats/{chat_id}/side-ask",
         {"question": "  ", "model": MOCK}),
        (f"/api/chats/{chat_id}/multi-ask",
         {"content": " ", "models": [MOCK, "mock::other"]}),
        (f"/api/chats/{chat_id}/append-exchange",
         {"question": " ", "answer": "a"}),
        (f"/api/chats/{chat_id}/append-exchange",
         {"question": "q", "answer": " "}),
        (f"/api/chats/{chat_id}/message-pair",
         {"user_content": " ", "assistant_content": "a"}),
    ]:
        resp = client.post(url, headers=auth, json=payload)
        assert resp.status_code == 422, (url, resp.text[:200])


# 3 ------------------------------------------------------------------ undo
def test_undo_damaged_row_plain_words(client, auth):
    from backend.database import AsyncSessionLocal
    from backend.undo_journal_models import UndoJournalEntry

    async def _seed():
        async with AsyncSessionLocal() as db:
            entry = UndoJournalEntry(
                user_id=await _user_id(db), action="x", surface="s",
                label="damaged one", inverse_kind="note_delete",
                payload_json="{not json", status="pending")
            db.add(entry)
            await db.commit()
            return entry.id

    entry_id = asyncio.run(_seed())
    resp = client.post(f"/api/undo/{entry_id}", headers=auth, json={})
    assert resp.status_code == 409, resp.text[:300]
    detail = resp.json()["detail"]
    assert "damaged" in detail
    assert "Expecting property name" not in detail
    entries = client.get("/api/undo?pending_only=false",
                         headers=auth).json()["entries"]
    mine = next(e for e in entries if e["id"] == entry_id)
    assert mine["status"] == "pending"  # retryable, never marked undone
    assert "Expecting" not in mine["error"]


# 4 ------------------------------------------------------------------ night
def test_night_cancel_running_or_finished_is_plain_409(client, auth):
    from backend.database import AsyncSessionLocal
    from backend.night_models import NightItem

    async def _seed(status):
        async with AsyncSessionLocal() as db:
            item = NightItem(user_id=await _user_id(db), kind="briefing",
                             title=f"{status} one", status=status,
                             night_date="2026-12-19")
            db.add(item)
            await db.commit()
            return item.id

    for status, words in [("running", "already running"),
                          ("done", "already finished")]:
        item_id = asyncio.run(_seed(status))
        resp = client.post(f"/api/night/queue/{item_id}/cancel",
                           headers=auth, json={})
        assert resp.status_code == 409, resp.text[:300]
        assert words in resp.json()["detail"]
    # Queued cancel and its idempotent repeat still succeed.
    resp = client.post("/api/night/queue", headers=auth, json={
        "kind": "briefing", "title": "cancel me"})
    item_id = resp.json()["item"]["id"]
    for _ in range(2):
        resp = client.post(f"/api/night/queue/{item_id}/cancel",
                           headers=auth, json={})
        assert resp.status_code == 200, resp.text[:300]
        assert resp.json()["item"]["status"] == "cancelled"


# 5 ------------------------------------------------------------------ plain
def test_circuit_breaker_is_plain_words():
    from backend.api_routes.chat_perfection_routes import \
        _plain_model_error

    plain = _plain_model_error(Exception(
        "Circuit breaker open for provider 'ollama'; "
        "retry after 59.9s"))
    assert "circuit" not in plain.lower()
    assert "pausing" in plain
    # Ordinary errors keep their (scrubbed) detail.
    assert "boom" in _plain_model_error(Exception("boom"))


# 6 ------------------------------------------------------------------ telling
def test_telling_spoken_marks_past_fifty(client, auth):
    from backend.database import AsyncSessionLocal
    from backend.telling_models import TellingEvent

    async def _seed():
        async with AsyncSessionLocal() as db:
            ids = []
            for i in range(60):
                event = TellingEvent(
                    user_id=await _user_id(db), source="reminder",
                    importance="needs-you", title=f"t{i}",
                    dedupe_key=f"fix20-spoken-{i}")
                db.add(event)
                await db.flush()
                ids.append(event.id)
            await db.commit()
            return ids

    ids = asyncio.run(_seed())
    resp = client.post("/api/telling/spoken", headers=auth,
                       json={"event_ids": ids})
    assert resp.status_code == 200, resp.text[:300]
    assert resp.json()["marked"] == 60
    # Repeat marks nothing new; oversized lists are a plain 422.
    resp = client.post("/api/telling/spoken", headers=auth,
                       json={"event_ids": ids})
    assert resp.json()["marked"] == 0
    resp = client.post("/api/telling/spoken", headers=auth,
                       json={"event_ids": ["x"] * 1001})
    assert resp.status_code == 422
