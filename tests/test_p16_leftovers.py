"""Phase 16 P16-LEFTOVERS — recorded Phase 15 leftovers closed.

1. Files/email FTS opt-in was env-only -> Settings toggles (per
   surface, plain language, honest disk cost); env var still works
   and wins when explicitly set.
2. Calendar search tail past 1,000 matching series was not pageable
   -> every match resolves, total counts pageable matches, stable
   order across pages.
3. Settings memory list showed the first 30 -> offset paging with
   exact total/has-more (headers keep the list response shape),
   store-level scan so post-filtered scope/status pages are honest.
4. No agent tool for local photo edits -> edit_photo (ask-tier,
   visible activity, real undo via owner-only media delete);
   email still has NO send tool. Tools 62 -> 63.
Counts stay 729/4/0; language held; flagged untouched; local only.
"""
from __future__ import annotations

import asyncio
import io
import os
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="p16left.db"):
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


def _auth(client, username="p16left_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        # Registration is first-account only; seed later accounts
        # directly (the P15-CAPABILITY precedent), then log in.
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
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _relogin(client, username="p16left_user"):
    """Log back in (restores session cookies after another account)."""
    resp = client.post("/api/auth/login", json={
        "username": username, "password": "StrongPass123!"})
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username="p16left_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return await db.scalar(
            select(User.id).where(User.username == username))


def _fts_tables(db_path):
    con = sqlite3.connect(db_path)
    try:
        return {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE name LIKE '%_fts'")}
    finally:
        con.close()


# --- 1. Settings toggle for files/email fast search -------------------------

def test_settings_toggle_builds_and_drops_fts(tmp_path, monkeypatch):
    monkeypatch.delenv("SANGAM_FILES_FTS", raising=False)
    monkeypatch.delenv("SANGAM_EMAIL_FTS", raising=False)
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    db_path = tmp_path / "p16left.db"

    on = client.put("/api/user/settings", headers=h, json={"settings": {
        "filesFastSearch": True, "emailFastSearch": False}})
    assert on.status_code == 200, on.text
    status = on.json()["fast_search"]
    assert status["files"] == {"enabled": True, "ready": True,
                               "source": "settings"}
    assert status["email"]["enabled"] is False
    assert "uploaded_files_fts" in _fts_tables(db_path)
    assert "email_messages_fts" not in _fts_tables(db_path)

    # The toggle persists in the settings blob like any other setting.
    got = client.get("/api/user/settings", headers=h).json()["settings"]
    assert got["filesFastSearch"] is True

    off = client.put("/api/user/settings", headers=h, json={"settings": {
        "filesFastSearch": False, "emailFastSearch": True}})
    assert off.status_code == 200, off.text
    assert off.json()["fast_search"]["email"]["ready"] is True
    tables = _fts_tables(db_path)
    assert "uploaded_files_fts" not in tables
    assert "email_messages_fts" in tables

    client.put("/api/user/settings", headers=h, json={"settings": {
        "filesFastSearch": False, "emailFastSearch": False}})


def test_env_var_still_wins_over_settings_toggle(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    db_path = tmp_path / "p16left.db"

    # Operator kill switch: env off beats a Settings opt-in.
    monkeypatch.setenv("SANGAM_FILES_FTS", "0")
    monkeypatch.delenv("SANGAM_EMAIL_FTS", raising=False)
    resp = client.put("/api/user/settings", headers=h, json={"settings": {
        "filesFastSearch": True, "emailFastSearch": False}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["fast_search"]["files"] == {
        "enabled": False, "ready": False, "source": "env"}
    assert "uploaded_files_fts" not in _fts_tables(db_path)

    # Operator opt-in: env on beats a Settings opt-out.
    monkeypatch.setenv("SANGAM_FILES_FTS", "1")
    resp = client.put("/api/user/settings", headers=h, json={"settings": {
        "filesFastSearch": False, "emailFastSearch": False}})
    assert resp.json()["fast_search"]["files"] == {
        "enabled": True, "ready": True, "source": "env"}
    assert "uploaded_files_fts" in _fts_tables(db_path)

    monkeypatch.delenv("SANGAM_FILES_FTS", raising=False)
    client.put("/api/user/settings", headers=h, json={"settings": {
        "filesFastSearch": False, "emailFastSearch": False}})
    assert "uploaded_files_fts" not in _fts_tables(db_path)


def test_startup_reads_settings_toggle(tmp_path, monkeypatch):
    """ensure_perf_indexes (startup) honours a saved toggle."""
    monkeypatch.delenv("SANGAM_FILES_FTS", raising=False)
    monkeypatch.delenv("SANGAM_EMAIL_FTS", raising=False)
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    client.put("/api/user/settings", headers=h, json={"settings": {
        "filesFastSearch": True, "emailFastSearch": False}})

    from backend import database
    from backend.database import ensure_perf_indexes, get_engine

    async def _restart():
        # Simulate a fresh process: ready/opt-in caches cleared, then
        # the startup path runs against the same database.
        database.reset_engine_for_testing()
        async with get_engine().begin() as conn:
            await ensure_perf_indexes(conn)

    asyncio.run(_restart())
    assert database.files_fts_ready() is True
    assert database.email_fts_ready() is False
    client.put("/api/user/settings", headers=h, json={"settings": {
        "filesFastSearch": False, "emailFastSearch": False}})


# --- 2. Calendar search tail past 1,000 series ------------------------------

def test_calendar_search_pages_past_1000_series(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    _auth(client, "p16left_other")
    h = _relogin(client)
    uid = asyncio.run(_user_id())
    other_uid = asyncio.run(_user_id("p16left_other"))
    now = datetime.now(UTC).replace(tzinfo=None)

    async def _seed():
        from backend.calendar_events import CalendarEvent
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            for i in range(1005):
                start = now + timedelta(days=i + 1)
                db.add(CalendarEvent(
                    id=f"ev{i:010d}", user_id=uid,
                    title=f"Dentist visit {i}", description="",
                    location="", starts_at=start,
                    ends_at=start + timedelta(hours=1)))
            # Another account's match never counts or pages in.
            db.add(CalendarEvent(
                id="evother00001", user_id=other_uid,
                title="Dentist secret", description="", location="",
                starts_at=now + timedelta(days=1),
                ends_at=now + timedelta(days=1, hours=1)))
            await db.commit()

    asyncio.run(_seed())

    first = client.get("/api/calendar/events", headers=h, params={
        "q": "dentist", "limit": 50, "offset": 0}).json()
    assert first["total"] == 1005
    assert first["has_more"] is True
    assert first["events"][0]["title"] == "Dentist visit 0"

    tail = client.get("/api/calendar/events", headers=h, params={
        "q": "dentist", "limit": 50, "offset": 1000}).json()
    assert [e["title"] for e in tail["events"]] == [
        f"Dentist visit {i}" for i in range(1000, 1005)]
    assert tail["total"] == 1005
    assert tail["has_more"] is False

    # A full page walk sees every match exactly once (stable order).
    seen = []
    for offset in range(0, 1005, 50):
        page = client.get("/api/calendar/events", headers=h, params={
            "q": "dentist", "limit": 50, "offset": offset}).json()
        seen += [e["event_id"] for e in page["events"]]
    assert len(seen) == 1005 and len(set(seen)) == 1005


# --- 3. Settings memory list paging -----------------------------------------

def test_memory_list_paging_with_exact_total(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())
    base = datetime(2026, 1, 1, tzinfo=UTC)

    async def _seed():
        from backend.memory.store import save_memory

        for i in range(35):
            await save_memory(
                f"Paging fact number {i}", user_id=uid,
                last_accessed=base + timedelta(days=i),
                created_at=base + timedelta(days=i))
        # Post-filtered scope: project memories must not shrink a
        # personal page or inflate its total.
        for i in range(5):
            await save_memory(
                f"Project fact {i}", user_id=uid, scope="project",
                project_id="proj-x",
                last_accessed=base + timedelta(days=100 + i),
                created_at=base + timedelta(days=100 + i))

    asyncio.run(_seed())

    page1 = client.get("/api/memory", headers=h,
                       params={"limit": 30, "offset": 0, "scope": "personal"})
    assert page1.status_code == 200, page1.text
    assert page1.headers["x-sangam-total"] == "35"
    assert page1.headers["x-sangam-has-more"] == "true"
    rows1 = page1.json()
    assert len(rows1) == 30
    assert rows1[0]["content"] == "Paging fact number 34"

    page2 = client.get("/api/memory", headers=h,
                       params={"limit": 30, "offset": 30, "scope": "personal"})
    assert page2.headers["x-sangam-total"] == "35"
    assert page2.headers["x-sangam-has-more"] == "false"
    rows2 = page2.json()
    assert [r["content"] for r in rows2] == [
        f"Paging fact number {i}" for i in range(4, -1, -1)]
    assert not {r["id"] for r in rows1} & {r["id"] for r in rows2}

    bad = client.get("/api/memory", headers=h, params={"offset": -1})
    assert bad.status_code == 422


def test_memory_search_offset_pages_ranked_results(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    from backend.api_routes import memory_routes
    from backend.memory.models import MemoryRecord

    ranked = [MemoryRecord(id=f"m{i}", content=f"ranked {i}",
                           score=1.0 - i / 100) for i in range(12)]

    async def fake_recall(query, top_k=3, **kwargs):
        return ranked[:top_k]

    monkeypatch.setattr(memory_routes, "recall", fake_recall)
    page = client.get("/api/memory", headers=h, params={
        "q": "ranked", "limit": 5, "offset": 5, "scope": "personal"})
    assert page.status_code == 200, page.text
    assert [r["id"] for r in page.json()] == [f"m{i}" for i in range(5, 10)]
    assert page.headers["x-sangam-has-more"] == "true"
    last = client.get("/api/memory", headers=h, params={
        "q": "ranked", "limit": 5, "offset": 10, "scope": "personal"})
    assert [r["id"] for r in last.json()] == ["m10", "m11"]
    assert last.headers["x-sangam-has-more"] == "false"


# --- 4. Agent tool for local photo edits ------------------------------------

def _png_bytes(colour=(120, 60, 30)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (40, 30), colour).save(buf, format="PNG")
    return buf.getvalue()


def test_edit_photo_tool_registered_ask_tier_with_undo():
    import backend.tools.builtin  # noqa: F401 — registers all tools
    from backend.permission_policy import (
        DEFAULT_APPROVAL_TOOLS,
        PERMISSION_MATRIX,
    )
    from backend.tools.registry import registry
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS
    from backend.tools.undo import UNDO_SPECS, undo_descriptor

    names = registry.list_all()
    assert len(names) == 105, names  # +P17 extract_web_page + everyday_tool + P47 workflow x7 + surface/settings x5 + what_needs_me + P48 undo x2 + delegate x4 + night x2 + P50-JARVIS x4 + P51-JARVIS x4 + RAA-F computer x11
    assert "edit_photo" in names
    # Email still has NO send tool.
    assert not any("email" in n and "send" in n for n in names)
    tool = registry.get("edit_photo")
    assert tool.requires_confirmation is True
    assert tool.read_only is False
    assert PERMISSION_MATRIX["edit_photo"] == "ask"
    assert "edit_photo" in DEFAULT_APPROVAL_TOOLS
    assert "edit_photo" in TOOL_RESULT_SCHEMAS
    assert UNDO_SPECS["edit_photo"][0] == "delete"
    desc = undo_descriptor("edit_photo", {"ok": True, "media_id": "abc123"})
    assert desc == {"kind": "delete", "path": "/media/abc123",
                    "label": "Undo"}


def test_edit_photo_handler_owner_scoped_and_original_kept(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())

    from backend.api_routes.media_routes import (
        _stored_media_file,
        load_media_attachment,
        save_media_file,
    )
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import edit_photo_handler

    original = _png_bytes()
    mine = save_media_file(original, "photo.png", "image/png",
                           owner_id=uid)
    theirs = save_media_file(original, "photo.png", "image/png",
                             owner_id="someone-else")

    async def _run():
        token = tool_owner_id.set(uid)
        try:
            ok = await edit_photo_handler(
                instruction="brighter", media_id=mine.id)
            other = await edit_photo_handler(
                instruction="brighter", media_id=theirs.id)
            bad = await edit_photo_handler(
                instruction="repaint the sky purple", media_id=mine.id)
            neither = await edit_photo_handler(instruction="brighter")
            return ok, other, bad, neither
        finally:
            tool_owner_id.reset(token)

    ok, other, bad, neither = asyncio.run(_run())
    assert ok["ok"] is True and ok["media_id"] != mine.id
    assert ok["markdown"] == f"![edited photo]({ok['image_url']})"
    assert "original" in ok["note"].lower()
    # Original bytes untouched; edited copy owned by the caller.
    assert _stored_media_file(mine).read_bytes() == original
    edited = load_media_attachment(ok["media_id"], user_id=uid)
    assert edited is not None and edited.kind == "image"
    assert "error" in other and "error" in bad and "error" in neither

    # Undo path: owner-only media delete.
    denied = client.delete(f"/api/media/{ok['media_id']}",
                           headers=_auth(client, "p16left_other"))
    assert denied.status_code == 404
    gone = client.delete(f"/api/media/{ok['media_id']}",
                         headers=_relogin(client))
    assert gone.status_code == 200, gone.text
    assert load_media_attachment(ok["media_id"], user_id=uid) is None
    assert client.get(f"/api/media/{ok['media_id']}",
                      headers=h).status_code == 404


def test_edit_photo_from_uploaded_file(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    _auth(client)
    _auth(client, "p16left_other")
    _relogin(client)
    uid = asyncio.run(_user_id())
    other_uid = asyncio.run(_user_id("p16left_other"))
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored = upload_dir / "stored-photo.png"
    stored.write_bytes(_png_bytes((30, 90, 140)))

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.models import UploadedFile

        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(
                id="filephoto001", owner_id=uid, filename="photo.png",
                stored_path=str(stored), extension="png",
                size_bytes=stored.stat().st_size))
            db.add(UploadedFile(
                id="filephoto002", owner_id=other_uid,
                filename="photo.png", stored_path=str(stored),
                extension="png", size_bytes=stored.stat().st_size))
            await db.commit()

    asyncio.run(_seed())
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import edit_photo_handler

    async def _run():
        token = tool_owner_id.set(uid)
        try:
            return (await edit_photo_handler(
                instruction="crop to square", file_id="filephoto001"),
                await edit_photo_handler(
                    instruction="crop to square", file_id="filephoto002"))
        finally:
            tool_owner_id.reset(token)

    ok, other = asyncio.run(_run())
    assert ok["ok"] is True and ok["media_id"]
    assert "error" in other


# --- Frontend pins -----------------------------------------------------------

def test_frontend_leftovers_wiring():
    js = _ROOT / "mainfiles" / "frontend" / "js"
    schema = (js / "shared" / "settings_schema.js").read_text(encoding="utf-8")
    assert "filesFastSearch" in schema and "emailFastSearch" in schema
    assert "disk" in schema.lower()
    assert "SANGAM_FILES_FTS" in schema  # developer depth one click deeper
    memory_ui = (js / "features" / "settings" / "memory-ui.js").read_text(encoding="utf-8")
    assert "data-mem-more" in memory_ui
    assert "Load more memories" in memory_ui
    assert "x-sangam-total" in memory_ui
    message_view = (js / "features" / "chat" / "message_view.js").read_text(encoding="utf-8")
    assert "edit_photo" in message_view
    assert "Editing your photo" in message_view
