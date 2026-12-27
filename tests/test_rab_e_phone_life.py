"""Round AB lane E — phone/life journeys: nothing silently changed.

Fresh hunt (probe + Chromium coarse-pointer measure) found:
share publish accepted ``confirmed: 1`` (publish floor is a real
yes), a calendar time that does not happen on DST spring-forward
day was silently shifted / refused with the wrong reason, calendar
description/location and email draft body/subject were silently
cut (wrong-shape values stringified like ``"['secret']"``), an
automation task of 200k characters saved whole, and calendar
chips/"+N more" + guide summaries measured 40px on coarse
pointers despite the 44px phone floor (surfaces.css clobbered it).
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="rab_e.db"):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="rab_e_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def test_share_publish_needs_a_real_yes(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h, data = _auth(client)
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Message, Project, User
    from sqlalchemy import select

    async def _seed():
        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            db.add(Project(id="proj-rab-e", user_id=user.id, name="P"))
            await db.flush()
            db.add(Chat(id="chat-rab-e", title="C",
                        project_id="proj-rab-e"))
            await db.flush()
            db.add(Message(id="a" * 12, chat_id="chat-rab-e",
                           role="user", content="hello share"))
            await db.commit()

    asyncio.run(_seed())
    preview = client.get("/api/chats/chat-rab-e/share?preview=true",
                         headers=h)
    assert preview.status_code == 200, preview.text
    revision = preview.json()["revision"]
    for bad in (1, 1.0, "true", "yes"):
        r = client.put("/api/chats/chat-rab-e/share", headers=h,
                       json={"confirmed": bad, "revision": revision})
        assert r.status_code == 422, (bad, r.text)
        status = client.get("/api/chats/chat-rab-e/share", headers=h)
        assert status.json()["share"] is None, bad
    r = client.put("/api/chats/chat-rab-e/share", headers=h,
                   json={"confirmed": True, "revision": revision})
    assert r.status_code == 200, r.text
    assert r.json()["share"]["token"]


def test_calendar_nonexistent_dst_time_refused_plainly(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    r = client.post("/api/calendar/events", headers=h, json={
        "title": "DST", "timezone": "America/New_York",
        "starts_at": "2027-03-14T02:30:00",
        "ends_at": "2027-03-14T04:30:00"})
    assert r.status_code == 422, r.text
    assert "does not happen" in r.json()["detail"]
    # A real time that day still saves at the typed wall time.
    r = client.post("/api/calendar/events", headers=h, json={
        "title": "DST ok", "timezone": "America/New_York",
        "starts_at": "2027-03-14T03:30:00",
        "ends_at": "2027-03-14T04:30:00"})
    assert r.status_code == 201, r.text
    assert r.json()["starts_at"] == "2027-03-14T07:30:00Z"


def test_calendar_text_never_silently_cut_or_stringified(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    base = {"title": "Dentist", "timezone": "Asia/Kolkata",
            "starts_at": "2027-01-28T09:00:00+05:30",
            "ends_at": "2027-01-28T10:00:00+05:30"}
    for patch in ({"description": "d" * 10001},
                  {"location": "l" * 201},
                  {"description": ["secret", "notes"]},
                  {"location": {"room": 5}},
                  {"title": ["Dentist"]},
                  {"color": 123}):
        r = client.post("/api/calendar/events", headers=h,
                        json={**base, **patch})
        assert r.status_code == 422, (patch, r.text)
        assert "nothing was saved" in r.json()["detail"] or \
            "too long" in r.json()["detail"], r.text
    r = client.post("/api/calendar/events", headers=h, json={
        **base, "description": "d" * 10000, "location": "l" * 200})
    assert r.status_code == 201, r.text
    assert len(r.json()["description"]) == 10000
    assert len(r.json()["location"]) == 200


def test_email_draft_never_silently_cut(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    for payload in ({"to": "a@example.com", "subject": "hi",
                     "body": "x" * 100001},
                    {"to": "a@example.com", "subject": "s" * 501,
                     "body": "x"},
                    {"to": "a@example.com", "subject": ["hi"],
                     "body": "x"},
                    {"to": "a@example.com", "subject": "hi",
                     "body": ["x"]}):
        r = client.post("/api/email/drafts", headers=h, json=payload)
        assert r.status_code == 422, (str(payload)[:60], r.text)
    assert client.get("/api/email/drafts", headers=h).json()["total"] == 0
    r = client.post("/api/email/drafts", headers=h, json={
        "to": "a@example.com", "subject": "s" * 500,
        "body": "x" * 100000})
    assert r.status_code == 201, r.text
    assert len(r.json()["body"]) == 100000


def test_automation_task_and_message_have_plain_caps(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    for payload in (
            {"name": "big", "trigger": "daily@09:00", "action": "agent",
             "config": {"task": "y" * 20001}},
            {"name": "big2", "trigger": "daily@09:00", "action": "chat",
             "config": {"message": "y" * 20001}},
            {"name": "badmodel", "trigger": "daily@09:00",
             "action": "agent",
             "config": {"task": "t", "model": ["m"]}}):
        r = client.post("/api/automations", headers=h, json=payload)
        assert r.status_code == 422, (payload["name"], r.text)
    r = client.post("/api/automations", headers=h, json={
        "name": "ok", "trigger": "daily@09:00", "action": "agent",
        "config": {"task": "y" * 20000}})
    assert r.status_code == 201, r.text
    # Born off, as always.
    got = client.get(f"/api/automations/{r.json()['id']}",
                     headers=h).json()
    assert got["enabled"] is False


def test_phone_44px_floor_not_clobbered_by_surfaces():
    """surfaces.css loads after style.css; its desktop 40px floors
    must not win on coarse pointers for calendar/guide targets."""
    surfaces = (_ROOT / "mainfiles/frontend/css/surfaces.css").read_text(
        encoding="utf-8")
    coarse = "\n".join(re.findall(
        r"@media \(pointer:coarse\)\{(.*?)\n\}", surfaces, re.S))
    for selector in (".calendar-chip", ".calendar-more",
                     ".ds-guide > summary"):
        assert selector in coarse, selector
    assert "min-height:44px" in coarse.replace(" ", "")


def test_calendar_editor_refuses_shifted_dst_time():
    js = (_ROOT / "mainfiles/frontend/js/features/calendar/calendar.js"
          ).read_text(encoding="utf-8")
    assert "does not happen" in js
    assert "localInputValue" in js
