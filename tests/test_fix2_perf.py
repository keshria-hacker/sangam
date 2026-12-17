"""FIX2-PERF (fix-and-perfect round 2, batch C): speed budgets.

Measured before (seeded probe, 300 chats / 7,000 messages, shared
throttled VM — bytes exact, wall noisy): first-load 426,415 B gz /
52 files; GET /notifications shipped the whole 50-row inbox on every
bell reopen with no ETag; GET /models shipped the full catalogue on
every boot/picker open with no ETag; knowledge search's chat lane
loaded full Chat rows (summary/key_topics/instructions) for up to
500 rows to read id+title; purify.min.js was a classic render-
blocking script while marked already deferred; the first-chat warm
thread slept 5 s, so a fast sign-in + "hi" raced it. After: both
GETs revalidate 304/0 B unchanged (full body same response on any
change), chat lane selects id+title, purify defers, warm delay 1 s.
No budget raised, no behaviour change. Full table:
docs/planning/phase51/FIX2-PERF.md.
"""
from __future__ import annotations

import asyncio
import inspect
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix2.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="fix2_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_notifications_revalidate_304_and_change_answers_full(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Notification, User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            for i in range(50):
                db.add(Notification(
                    user_id=user.id, dedup_key=f"fix2-{i}",
                    kind="automation_done", title=f"Run {i} finished",
                    body="x" * 200, source_type="automation",
                    source_id="src", run_id=None))
            await db.commit()

    asyncio.run(seed())
    first = client.get("/api/notifications", headers=headers)
    assert first.status_code == 200
    assert len(first.json()["notifications"]) == 50
    etag = first.headers.get("etag")
    assert etag
    again = client.get("/api/notifications", headers={
        **headers, "X-Sangam-If-None-Match": etag})
    assert again.status_code == 304
    assert again.content == b""
    # unread_only is a different representation: same etag must not 304
    # a body it never described when the payload differs... here all 50
    # are unread, so the bodies are identical and 304 is exact; mark
    # one read and both variants must answer full with a new etag.
    note_id = first.json()["notifications"][0]["id"]
    r = client.post(f"/api/notifications/{note_id}/read", headers=headers)
    assert r.status_code == 200
    changed = client.get("/api/notifications", headers={
        **headers, "X-Sangam-If-None-Match": etag})
    assert changed.status_code == 200
    assert changed.headers.get("etag") != etag
    assert changed.json()["notifications"][0]["read"] is True


def test_models_revalidate_304_and_shape_unchanged(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    first = client.get("/api/models", headers=headers)
    assert first.status_code == 200, first.text
    models = first.json()
    assert isinstance(models, list) and models
    # Wire shape is exactly the ModelInfo schema (no field added/lost
    # by bypassing response_model serialisation).
    from backend.schemas import ModelInfo

    for entry in models:
        assert set(entry) == set(ModelInfo.model_fields)
        ModelInfo.model_validate(entry)
    etag = first.headers.get("etag")
    assert etag
    again = client.get("/api/models", headers={
        **headers, "X-Sangam-If-None-Match": etag})
    assert again.status_code == 304
    assert again.content == b""
    # A bogus validator answers the full body, never a stale 304.
    bogus = client.get("/api/models", headers={
        **headers, "X-Sangam-If-None-Match": '"bogus"'})
    assert bogus.status_code == 200
    assert bogus.json() == models


def test_knowledge_search_chat_lane_narrow_and_exact(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    for title in ("Needle alpha", "needle beta", "Other topic"):
        r = client.post("/api/chats", headers=headers,
                        json={"title": title, "model": "mock::smoke-test"})
        assert r.status_code == 200, r.text
    r = client.get("/api/knowledge/search?q=needle&types=chat",
                   headers=headers)
    assert r.status_code == 200, r.text
    results = r.json()["results"]
    assert sorted(x["label"] for x in results) == ["Needle alpha", "needle beta"]
    assert all(x["type"] == "chat" and x["id"] for x in results)
    # Fuzzy pool path (narrowed too) still finds subsequence matches.
    r = client.get("/api/knowledge/search?q=ndl&types=chat&fuzzy=true",
                   headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["results"]
    # The lane must not select full Chat rows again.
    source = (_ROOT / "mainfiles/backend/api_routes"
              / "knowledge_routes.py").read_text(encoding="utf-8")
    lane = source[source.index('if "chat" in selected:'):]
    lane = lane[:lane.index('if "note" in selected:')]
    assert "select(Chat.id, Chat.title)" in lane
    assert "select(Chat)" not in lane


def test_purify_defers_like_marked_and_frontend_etag_pins():
    index = (_FRONTEND / "index.html").read_text(encoding="utf-8")
    assert '<script defer src="js/vendor/marked.min.js"></script>' in index
    assert '<script defer src="js/vendor/purify.min.js"></script>' in index
    assert '<script src="js/vendor/purify.min.js"></script>' not in index
    notif = (_FRONTEND / "js/features/notifications"
             / "notifications.js").read_text(encoding="utf-8")
    assert "X-Sangam-If-None-Match" in notif
    assert "res.status === 304" in notif
    assert "notificationsEtag = null" in notif  # error clears validator
    models = (_FRONTEND / "js/features/models"
              / "models.js").read_text(encoding="utf-8")
    assert "catalogEtag" in models and "catalogSnapshot" in models
    assert "response.status === 304" in models


def test_first_chat_warm_delay_is_one_second():
    from backend.main import _warm_first_chat_paths

    default = inspect.signature(
        _warm_first_chat_paths).parameters["delay_seconds"].default
    assert default == 1.0
    # Zero-delay warm is best-effort and never raises (test env: the
    # collections may be unavailable, each part is guarded).
    _warm_first_chat_paths(delay_seconds=0)
