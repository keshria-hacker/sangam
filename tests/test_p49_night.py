"""P49-NIGHT: idea mining + Night work UI surface (REQ-I-04/05/06).

Mining is deterministic, local and read-only: suggestions from
open tasks/goals/notes/chat marker lines with plain reasons,
secrets redacted, no-repeat against the night queue, and never a
chosen spend — confirming still needs the user's own explicit
cap through the P48 queue envelope. The UI surface is a lazy
Work section (queue list, caps, morning report, cancel, honest
empty states).
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from sqlalchemy import select  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'night.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="night_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    if r.status_code != 201:
        async def _seed():
            from backend.auth import _hash_password
            from backend.database import AsyncSessionLocal
            from backend.models import User

            async with AsyncSessionLocal() as db:
                exists = (await db.execute(select(User).where(
                    User.username == username))).scalars().first()
                if exists is None:
                    db.add(User(username=username, password_salt="00",
                                password_hash=_hash_password(
                                    "StrongPass123!", "00")))
                    await db.commit()

        asyncio.run(_seed())
        r = client.post("/api/auth/login", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username="night_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(User).where(
            User.username == username))).scalars().first()
        return row.id




def _seed(user_id: str, other_id: str) -> None:
    async def run():
        from backend.database import AsyncSessionLocal
        from backend.goal_models import Goal, Task
        from backend.models import Chat, Message, Notebook, NotebookNote
        from backend.quick_note_models import QuickNote

        now = datetime.now(UTC).replace(tzinfo=None)
        async with AsyncSessionLocal() as db:
            db.add_all([
                Task(id="task-open1", user_id=user_id,
                     title="Finish the Sangam poster",
                     description="Poster draft is half done",
                     status="in_progress", priority="high",
                     created_at=now, updated_at=now),
                Task(id="task-done1", user_id=user_id,
                     title="Already finished thing", status="done",
                     created_at=now, updated_at=now),
                Task(id="task-other", user_id=other_id,
                     title="Someone else's secret task",
                     status="todo", created_at=now, updated_at=now),
                Goal(id="goal-1", user_id=user_id,
                     title="Learn harmonium basics", status="active",
                     created_at=now, updated_at=now),
                QuickNote(
                    id="note-1", user_id=user_id, title="Ideas",
                    body=("- [ ] Draft the Diwali greeting card\n"
                          "- [x] Done line must not appear\n"
                          "TODO: email the report to a@b.example "
                          "with api_key=sk-1234567890abcdef\n"
                          "plain prose, no marker"),
                    pinned=True, created_at=now, updated_at=now),
                QuickNote(
                    id="note-old", user_id=user_id, title="Old",
                    body="TODO: ancient idea outside lookback",
                    created_at=now - timedelta(days=60),
                    updated_at=now - timedelta(days=60)),
                Notebook(id="nb-1", user_id=user_id, name="Research",
                         created_at=now, updated_at=now),
                NotebookNote(
                    id="nbn-1", user_id=user_id, notebook_id="nb-1",
                    title="Reading",
                    content="Next: summarise chapter four",
                    created_at=now),
                Chat(id="chat-1", owner_id=user_id,
                     title="Planning", created_at=now, updated_at=now),
                Message(id="msg-1", chat_id="chat-1", role="user",
                        content="Idea: build a small plant diary",
                        created_at=now),
                Message(id="msg-2", chat_id="chat-1", role="assistant",
                        content="TODO: assistant words are not mined",
                        created_at=now),
            ])
            await db.commit()

    asyncio.run(run())


def test_mining_rules_pure():
    from backend.night_mining import marker_lines, redact

    lines = marker_lines(
        "- [ ] open box\n- [x] closed box\nTODO: do it\n"
        "Idea: a thought\njust prose\nNext - later step")
    assert lines == ["open box", "do it", "a thought", "later step"]
    cleaned = redact("mail a@b.example key sk-1234567890abcdef "
                     "password=hunter2")
    assert "a@b.example" not in cleaned
    assert "sk-1234567890abcdef" not in cleaned
    assert "hunter2" not in cleaned
    assert "[email hidden]" in cleaned and "[secret hidden]" in cleaned


def test_suggestions_ranked_redacted_owner_scoped_no_write(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    other_headers = _auth(client, "night_other")
    user_id = asyncio.run(_user_id())
    other_id = asyncio.run(_user_id("night_other"))
    _seed(user_id, other_id)
    assert other_headers  # second account exists for isolation

    r = client.get("/api/night/suggestions", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    titles = [s["title"] for s in data["suggestions"]]
    assert titles[0] == "Finish the Sangam poster"  # open+started+high
    assert "Learn harmonium basics" in titles
    assert "Draft the Diwali greeting card" in titles
    assert "summarise chapter four" in titles
    assert "build a small plant diary" in titles
    joined = " ".join(titles)
    assert "Already finished" not in joined
    assert "Someone else" not in joined
    assert "Done line" not in joined
    assert "ancient idea" not in joined
    assert "assistant words" not in joined

    body = r.text
    assert "a@b.example" not in body
    assert "sk-1234567890abcdef" not in body
    for suggestion in data["suggestions"]:
        assert suggestion["budget_usd_cap"] is None
        assert suggestion["requires_explicit_cap"] is True
        assert suggestion["reasons"]
        assert "data from the user's own" in suggestion["task"]
    email_one = next(s for s in data["suggestions"]
                     if "email the report" in s["title"])
    assert email_one["needs_care"] is True
    assert any("stop for your approval" in reason
               for reason in email_one["reasons"])
    assert "nothing is queued and nothing is spent" in data["note"]
    assert data["caps"]["max_budget_usd_per_item"] == 1.0

    # Read-only: mining queued nothing.
    queue = client.get("/api/night/queue", headers=headers).json()
    assert queue["items"] == []

    # Confirming without his own cap still refuses (P48 envelope);
    # with a cap it queues, and then mining stops suggesting it.
    poster = data["suggestions"][0]
    refused = client.post("/api/night/queue", headers=headers, json={
        "kind": "agent", "title": poster["title"],
        "task": poster["task"]})
    assert refused.status_code == 422
    queued = client.post("/api/night/queue", headers=headers, json={
        "kind": "agent", "title": poster["title"],
        "task": poster["task"], "budget_usd_cap": 0.5,
        "dedupe_key": f"suggestion:{poster['id']}"})
    assert queued.status_code == 200, queued.text
    again = client.get("/api/night/suggestions", headers=headers).json()
    assert poster["title"] not in [s["title"]
                                   for s in again["suggestions"]]

    # Cancel removes it from tonight; a cancelled title is not
    # re-suggested (his "no" is respected).
    item_id = queued.json()["item"]["id"]
    cancelled = client.post(f"/api/night/queue/{item_id}/cancel",
                            headers=headers, json={})
    assert cancelled.json()["item"]["status"] == "cancelled"
    after = client.get("/api/night/suggestions", headers=headers).json()
    assert poster["title"] not in [s["title"]
                                   for s in after["suggestions"]]


def test_suggestions_empty_state_and_caps(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "night_empty")
    r = client.get("/api/night/suggestions", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["suggestions"] == []
    report = client.get("/api/night/report", headers=headers).json()
    assert report["report"]["counts"]["done"] == 0
    assert "nothing was queued" in report["report"]["summary"]


def test_night_ui_surface_wiring():
    features = (_ROOT / "mainfiles/frontend/js/features/tabs"
                / "features.js").read_text(encoding="utf-8")
    assert "id: 'work.night'" in features
    assert "../night/night.js" in features
    assert "icon: 'fa-moon'" in features
    ui = (_ROOT / "mainfiles/frontend/js/features/night"
          / "night.js").read_text(encoding="utf-8")
    for needle in ("/night/suggestions", "/night/queue",
                   "/night/settings", "/night/report", "/night/run-due",
                   "/cancel", "No suggestions right now",
                   "Nothing queued", "No morning report yet",
                   "Type a budget cap first", "Not tonight",
                   "Cancel this task", "Your limits", "Morning report"):
        assert needle in ui, needle
    # The cap box starts empty: no pre-filled spend anywhere.
    assert "input.value = caps" in ui  # caps form only
    assert "budget_usd_cap: cap" in ui
    manifest = (_ROOT / "mainfiles/backend"
                / "capability_manifest.py").read_text(encoding="utf-8")
    assert '"work.night"' in manifest
    assert '"queue_for_night": "work.night"' in manifest
    assert '"night_report": "work.night"' in manifest
