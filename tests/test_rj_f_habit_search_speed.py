"""Round J lane F: habit delete Undo + knowledge search parity/speed.

Reproduced at e967eb9e7 (seeded TestClient, throttled VM):
- Deleting a habit was permanent ({"ok": true}, no undo handle) —
  the habit and its whole tick history went, while life entries
  beside it on the same screen restore through the journal.
- Knowledge search disagreed with itself: "cat budget" found the
  chat (every word, FIX8-CHAT) but not the document holding both
  words (whole string as one substring); a quoted phrase
  '"budget review"' found nothing at all outside chats (the quote
  characters were searched). Memories/notes had the substring rule.
- Seeded speed: 20 documents x 1.1 MB extracted text + 3,000
  matching messages, knowledge search "needleword" ~3.9 s — the
  snippet helper flattened every result's full text (~200 ms/MB)
  and the chat enrichment fetched every matching message's content
  to keep the first per chat.
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch, db_name="rjf.db"):
    from backend.config import settings
    from backend.database import (Base, _register_models, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="rjf_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        # Registration closes after the first account; seed the
        # second user directly (the test_g3 pattern).
        import secrets

        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async def _seed():
            salt = secrets.token_hex(16)
            async with AsyncSessionLocal() as db:
                db.add(User(username=username, password_salt=salt,
                            password_hash=_hash_password(
                                creds["password"], salt)))
                await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# --- habit delete Undo ------------------------------------------------

def test_habit_delete_undo_restores_ticks(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "rjf-habit.db")
    headers = _auth(client)
    habit = client.post("/api/everyday/habits", headers=headers,
                        json={"title": "Morning walk"}).json()["habit"]
    today = datetime.now(UTC).date()
    for back in (2, 1, 0):
        day = (today - timedelta(days=back)).isoformat()
        resp = client.post(
            f"/api/everyday/habits/{habit['id']}/check",
            headers=headers, json={"day": day})
        assert resp.status_code == 200, resp.text
    deleted = client.delete(f"/api/everyday/habits/{habit['id']}",
                            headers=headers)
    assert deleted.status_code == 200, deleted.text
    undo_id = deleted.json().get("undo_journal_id")
    assert undo_id, deleted.text
    assert client.get("/api/everyday/habits",
                      headers=headers).json()["habits"] == []

    # Another account cannot spend the undo.
    other = _auth(client, "rjf_other")
    assert client.post(f"/api/undo/{undo_id}",
                       headers=other, json={}).status_code == 404

    undone = client.post(f"/api/undo/{undo_id}",
                         headers=headers, json={})
    assert undone.status_code == 200, undone.text
    assert "3 ticks" in undone.json()["message"]
    habits = client.get(
        f"/api/everyday/habits?today={today.isoformat()}",
        headers=headers).json()["habits"]
    assert len(habits) == 1
    assert habits[0]["id"] == habit["id"]
    assert habits[0]["title"] == "Morning walk"
    assert habits[0]["total_checkins"] == 3
    assert habits[0]["streak"] == 3
    assert habits[0]["checked_today"] is True

    # Exactly once.
    again = client.post(f"/api/undo/{undo_id}",
                        headers=headers, json={})
    assert again.status_code == 409, again.text


def test_habit_undo_refuses_when_list_full(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "rjf-cap.db")
    headers = _auth(client)
    habit = client.post("/api/everyday/habits", headers=headers,
                        json={"title": "Doomed"}).json()["habit"]
    undo_id = client.delete(f"/api/everyday/habits/{habit['id']}",
                            headers=headers).json()["undo_journal_id"]
    for i in range(100):
        resp = client.post("/api/everyday/habits", headers=headers,
                           json={"title": f"Habit {i}"})
        assert resp.status_code == 201, resp.text
    refused = client.post(f"/api/undo/{undo_id}",
                          headers=headers, json={})
    assert refused.status_code == 409, refused.text
    assert "100 habits" in refused.text
    # Entry stays pending: freeing a slot lets the same undo land.
    habits = client.get("/api/everyday/habits",
                        headers=headers).json()["habits"]
    client.delete(f"/api/everyday/habits/{habits[0]['id']}",
                  headers=headers)
    landed = client.post(f"/api/undo/{undo_id}",
                         headers=headers, json={})
    assert landed.status_code == 200, landed.text
    titles = [h["title"] for h in client.get(
        "/api/everyday/habits", headers=headers).json()["habits"]]
    assert "Doomed" in titles and len(titles) == 100


def test_habit_delete_ui_offers_undo():
    life = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    assert "permanently removed" not in life
    assert "Undo brings it back with its tick history." in life


# --- knowledge search word parity -------------------------------------

def test_split_search_rule():
    from backend.search_depth import split_search

    assert split_search("cat budget") == ["cat", "budget"]
    assert split_search('"budget review"') == ["budget review"]
    assert split_search('""') == ['""']
    assert split_search("  ") == []
    assert split_search("one") == ["one"]


def test_knowledge_search_words_and_phrase(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "rjf-search.db")
    headers = _auth(client)
    resp = client.post("/api/files", headers=headers, files={
        "file": ("notes.md",
                 b"The budget review is Friday. Separately, "
                 b"the cat sleeps.",
                 "text/markdown")})
    assert resp.status_code == 200, resp.text
    resp = client.post("/api/chats/import", headers=headers, json={
        "format": "sangam.chat", "version": 1,
        "conversation": {"title": "Pets and money"},
        "messages": [{"role": "user", "content": "the cat sleeps"},
                     {"role": "assistant",
                      "content": "budget noted"}]})
    assert resp.status_code == 201, resp.text

    def kinds(q):
        resp = client.get("/api/knowledge/search", headers=headers,
                          params={"q": q})
        assert resp.status_code == 200, resp.text
        return {(r["type"], r["label"]) for r in resp.json()["results"]}

    # Every word, any order — document and chat agree now.
    assert kinds("cat budget") == {("document", "notes.md"),
                                    ("chat", "Pets and money")}
    # A quoted phrase is a phrase, quotes not searched literally.
    assert kinds('"budget review"') == {("document", "notes.md")}
    assert kinds('"cat budget"') == set()
    # Files search shares the rule.
    files = client.get("/api/files", headers=headers,
                       params={"q": "cat budget"}).json()["files"]
    assert [f["filename"] for f in files] == ["notes.md"]
    assert files[0]["match_snippet"]


def test_memory_search_words_and_phrase(monkeypatch):
    from backend.memory import store

    docs = {"m1": "The budget review is Friday; the cat sleeps.",
            "m2": "Only the budget here.",
            "m3": "budget review together"}

    class FakeCollection:
        def get(self, where=None, limit=50, include=None,
                where_document=None):
            ids = list(docs)
            if where_document:
                pattern = where_document["$regex"]
                ids = [i for i in ids
                       if re.search(pattern, docs[i])]
            ids = ids[:limit]
            return {"ids": ids,
                    "documents": [docs[i] for i in ids],
                    "metadatas": [{} for _ in ids]}

    monkeypatch.setattr(store, "_get_collection",
                        lambda: FakeCollection())
    found = asyncio.run(store.list_memories(
        user_id="u1", limit=20, text_query="cat budget"))
    assert [r.id for r in found] == ["m1"]
    found = asyncio.run(store.list_memories(
        user_id="u1", limit=20, text_query='"budget review"'))
    assert {r.id for r in found} == {"m1", "m3"}


def test_note_search_words_and_phrase(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_MEMORY_NOTES_DIR", str(tmp_path))
    (tmp_path / "2026-12-26-note.md").write_text(
        "---\ntitle: Friday plan\n---\n"
        "The budget review is Friday. The cat sleeps.\n",
        encoding="utf-8")
    from backend.memory.markdown_notes import search_memory_notes

    assert [n["label"] for n in search_memory_notes(
        "cat budget", 20)] == ["Friday plan"]
    assert [n["label"] for n in search_memory_notes(
        '"budget review"', 20)] == ["Friday plan"]
    assert search_memory_notes('"cat budget"', 20) == []


# --- snippet speed shape ----------------------------------------------

def test_match_snippet_big_text_and_phrase_newline():
    from backend.api_routes.common import match_snippet

    big = "lorem ipsum dolor sit amet " * 40000 + "needleword tail"
    snippet = match_snippet(big, ["needleword"])
    assert snippet and "needleword tail" in snippet
    assert snippet.startswith("…") and len(snippet) <= 142
    # Phrase across a newline still explains itself.
    assert match_snippet("the budget\nreview is Friday",
                         ["budget review"]) == \
        "the budget review is Friday"
    assert match_snippet("nothing here", ["needleword"]) is None
    assert match_snippet("a\n\n b\tquokka", ["QUOKKA"]) == "a b quokka"
