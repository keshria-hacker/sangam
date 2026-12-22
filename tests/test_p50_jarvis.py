"""P50-JARVIS: night queue management + telling preferences tools.

Phase 50 re-audit (86 tools / 37 surfaces): navigation
(open_surface), settings read/change, undo from chat and
queue/report for night work already existed. The real gaps closed
here: "what is queued tonight?" / "cancel tonight's task" and
"when will you tell me things?" / "don't tell me after 10pm" were
not operable from a prompt. Four tools, owner-scoped, approval on
the telling change, journaled undo for both writes.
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
        f"sqlite+aiosqlite:///{tmp_path / 'p50.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p50_user"):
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


async def _user_id(username="p50_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(User).where(
            User.username == username))).scalars().first()
        return row.id


def _run(coro):
    return asyncio.run(coro)


def test_wiring_approval_and_routing():
    from backend.capability_manifest import TOOL_SURFACE
    from backend.capability_orchestration import BUILTIN_TOOL_NAMES, detect_capability_signals
    from backend.code_agent import CHAT_AGENT_TOOLS
    from backend.permission_policy import DEFAULT_APPROVAL_TOOLS, PERMISSION_MATRIX
    from backend.providers import CHAT_APPROVAL_TOOLS
    from backend.tools.feature_tools import FEATURE_TOOLS
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS
    from backend.tools.undo import undo_descriptor
    from backend.voice.session import is_sensitive_tool

    new = {"list_night_queue", "cancel_night_item",
           "get_telling_preferences", "set_telling_preferences"}
    assert new <= {t.name for t in FEATURE_TOOLS}
    assert new <= BUILTIN_TOOL_NAMES
    assert new <= set(CHAT_AGENT_TOOLS)
    assert new <= set(TOOL_RESULT_SCHEMAS)
    assert TOOL_SURFACE["list_night_queue"] == "work.night"
    assert TOOL_SURFACE["cancel_night_item"] == "work.night"
    assert TOOL_SURFACE["get_telling_preferences"] == "core"
    assert TOOL_SURFACE["set_telling_preferences"] == "core"
    # Reads allow; writes ask in the agent loop.
    assert PERMISSION_MATRIX["list_night_queue"] == "allow"
    assert PERMISSION_MATRIX["get_telling_preferences"] == "allow"
    assert PERMISSION_MATRIX["cancel_night_item"] == "ask"
    assert PERMISSION_MATRIX["set_telling_preferences"] == "ask"
    assert {"cancel_night_item",
            "set_telling_preferences"} <= DEFAULT_APPROVAL_TOOLS
    # Chat gate: telling change waits for Allow; cancelling queued
    # spend never waits (cancel_delegation precedent).
    assert "set_telling_preferences" in CHAT_APPROVAL_TOOLS
    assert "cancel_night_item" not in CHAT_APPROVAL_TOOLS
    # Voice: telling change tap-only; spoken cancel stays allowed.
    assert is_sensitive_tool("set_telling_preferences")
    assert not is_sensitive_tool("cancel_night_item")
    # Undo descriptors: journal-only restore, honest without a
    # journal id.
    for name in ("cancel_night_item", "set_telling_preferences"):
        undo = undo_descriptor(name, {"ok": True})
        assert undo["kind"] == "none" and "undo copy" in undo["reason"]
        undo = undo_descriptor(
            name, {"ok": True, "undo_journal_id": "abc123"})
        assert undo["path"] == "/undo/abc123"
    # Deterministic routing for weak models.
    for prompt, tool in (
            ("what is queued tonight?", "list_night_queue"),
            ("cancel tonight's report task", "cancel_night_item"),
            ("what are my quiet hours", "get_telling_preferences"),
            ("don't tell me after 10pm", "set_telling_preferences")):
        signals = detect_capability_signals(prompt, None, None)
        assert signals.get(f"explicit_{tool}"), (prompt, signals)


def test_night_queue_list_cancel_undo_owner_scope(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    _auth(client, "p50_other")

    async def scenario():
        from backend.auth import tool_owner_id
        from backend.database import AsyncSessionLocal
        from backend.tools.feature_tools import (
            cancel_night_item_handler,
            list_night_queue_handler,
            queue_for_night_handler,
        )
        from backend.undo_journal import undo_entry

        # No owner: honest refusal.
        assert "error" in await list_night_queue_handler()
        assert "error" in await cancel_night_item_handler(title="x")

        uid = await _user_id()
        other = await _user_id("p50_other")
        token = tool_owner_id.set(uid)
        try:
            soon = (datetime.now(UTC).replace(tzinfo=None)
                    + timedelta(hours=3)).isoformat()
            a = await queue_for_night_handler(
                title="Morning brief", kind="briefing",
                run_after=soon)
            b = await queue_for_night_handler(
                title="Backup check", kind="backup", run_after=soon)
            assert a["ok"] and b["ok"], (a, b)

            listed = await list_night_queue_handler()
            assert listed["ok"] and listed["queued_count"] == 2
            assert listed["visible_action"]["surface_id"] == "work.night"
            filtered = await list_night_queue_handler(status="done")
            assert filtered["count"] == 0
            bad = await list_night_queue_handler(status="sleeping")
            assert "status must be one of" in bad["error"]

            # Ambiguous / unknown titles refuse plainly, change nothing.
            assert "error" in await cancel_night_item_handler()
            missing = await cancel_night_item_handler(title="nope")
            assert "No queued night task" in missing["error"]

            # Cancel by partial title; journaled.
            cancelled = await cancel_night_item_handler(title="brief")
            assert cancelled["ok"], cancelled
            assert cancelled["item"]["status"] == "cancelled"
            assert cancelled["undo_journal_id"]
            again = await cancel_night_item_handler(
                item_id=a["item"]["id"])
            assert again["ok"] and again["already_cancelled"]
            assert "undo_journal_id" not in again

            # Undo re-queues while the start is still ahead.
            async with AsyncSessionLocal() as db:
                undone = await undo_entry(
                    db, uid, cancelled["undo_journal_id"])
            assert undone["ok"] and "queued" in undone["message"]
            listed = await list_night_queue_handler(status="queued")
            assert listed["queued_count"] == 2
        finally:
            tool_owner_id.reset(token)

        # Owner scope: the other account sees an empty queue and
        # cannot cancel this account's item by id.
        token = tool_owner_id.set(other)
        try:
            listed = await list_night_queue_handler()
            assert listed["count"] == 0
            stolen = await cancel_night_item_handler(
                item_id=a["item"]["id"])
            assert "not found" in stolen["error"]
        finally:
            tool_owner_id.reset(token)

    _run(scenario())


def test_cancel_running_and_past_start_undo_refuse(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)

    async def scenario():
        from backend.auth import tool_owner_id
        from backend.database import AsyncSessionLocal
        from backend.night_models import NightItem
        from backend.tools.feature_tools import cancel_night_item_handler, queue_for_night_handler
        from backend.undo_journal import UndoError, undo_entry

        uid = await _user_id()
        token = tool_owner_id.set(uid)
        try:
            # FIX5-JARVIS: explicit starts >5 min past are refused
            # at queue time; inside the grace window the item
            # queues and undo must still refuse.
            past = (datetime.now(UTC).replace(tzinfo=None)
                    - timedelta(minutes=1)).isoformat()
            queued = await queue_for_night_handler(
                title="Late brief", kind="briefing", run_after=past)
            assert queued["ok"], queued
            cancelled = await cancel_night_item_handler(
                item_id=queued["item"]["id"])
            assert cancelled["ok"] and cancelled["undo_journal_id"]
            # Undo would run it straight away: refused, plainly.
            async with AsyncSessionLocal() as db:
                try:
                    await undo_entry(db, uid,
                                     cancelled["undo_journal_id"])
                    raise AssertionError("undo should refuse")
                except UndoError as exc:
                    assert "already passed" in str(exc)

            running = await queue_for_night_handler(
                title="Running brief", kind="briefing")
            async with AsyncSessionLocal() as db:
                item = await db.get(NightItem, running["item"]["id"])
                item.status = "running"
                await db.commit()
            refused = await cancel_night_item_handler(
                item_id=running["item"]["id"])
            assert "already running" in refused["error"]
        finally:
            tool_owner_id.reset(token)

    _run(scenario())


def test_telling_preferences_get_set_undo_owner_scope(tmp_path,
                                                      monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    _auth(client, "p50_other")

    async def scenario():
        from backend.auth import tool_owner_id
        from backend.database import AsyncSessionLocal
        from backend.tools.feature_tools import (
            get_telling_preferences_handler,
            set_telling_preferences_handler,
        )
        from backend.undo_journal import undo_entry

        assert "error" in await get_telling_preferences_handler()
        assert "error" in await set_telling_preferences_handler(
            enabled=False)

        uid = await _user_id()
        other = await _user_id("p50_other")
        token = tool_owner_id.set(uid)
        try:
            got = await get_telling_preferences_handler()
            assert got["ok"] and got["preferences"]["enabled"] is True
            assert "Quiet hours" in got["summary"]

            # Partial change merges; untouched fields survive.
            changed = await set_telling_preferences_handler(
                quiet_start="22:30", quiet_end="06:30",
                timezone="Asia/Kolkata",
                sources={"budget": False})
            assert changed["ok"] and changed["changed"], changed
            prefs = changed["preferences"]
            assert prefs["quiet_start"] == "22:30"
            assert prefs["timezone"] == "Asia/Kolkata"
            assert prefs["sources"]["budget"] is False
            assert prefs["sources"]["reminder"] is True
            assert changed["undo_journal_id"]

            # No-op change journals nothing.
            noop = await set_telling_preferences_handler(
                quiet_start="22:30", quiet_end="06:30")
            assert noop["ok"] and noop["changed"] is False
            assert "undo_journal_id" not in noop

            # Bad shapes refuse plainly and change nothing.
            for kwargs in ({"quiet_start": "25:99"},
                           {"timezone": "Nowhere/Nope"},
                           {"sources": {"secrets": True}},
                           {"enabled": "yes"}):
                refused = await set_telling_preferences_handler(**kwargs)
                assert "error" in refused, kwargs
            got = await get_telling_preferences_handler()
            assert got["preferences"]["quiet_start"] == "22:30"

            # Undo restores the previous rules for real.
            async with AsyncSessionLocal() as db:
                undone = await undo_entry(
                    db, uid, changed["undo_journal_id"])
            assert undone["ok"]
            got = await get_telling_preferences_handler()
            assert got["preferences"]["quiet_start"] == "22:00"
            assert got["preferences"]["sources"]["budget"] is True

            # Clearing quiet hours + silencing, in plain words.
            off = await set_telling_preferences_handler(
                quiet_start="off")
            assert off["ok"]
            assert off["preferences"]["quiet_start"] is None
            assert "No quiet hours" in off["summary"]
        finally:
            tool_owner_id.reset(token)

        # Owner scope: other account still has defaults.
        token = tool_owner_id.set(other)
        try:
            got = await get_telling_preferences_handler()
            assert got["preferences"]["quiet_start"] == "22:00"
        finally:
            tool_owner_id.reset(token)

    _run(scenario())
