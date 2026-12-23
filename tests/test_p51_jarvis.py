"""P51-JARVIS: automation depth + extensions status tools.

P50 audit left work.automations Partial (no edit / run-now / run
history by prompt) and library.extensions Missing (not even
status). Four tools close that on existing backends: edit never
flips on/off and is journaled, run-now is exactly-once and
honestly cannot be undone, history is secret-scrubbed, extensions
are read-only status.
"""
from __future__ import annotations

import asyncio
import os
import sys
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
        f"sqlite+aiosqlite:///{tmp_path / 'p51.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p51_user"):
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


async def _user_id(username="p51_user"):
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
    from backend.capability_orchestration import (
        BUILTIN_TOOL_NAMES,
        detect_capability_signals,
    )
    from backend.code_agent import CHAT_AGENT_TOOLS
    from backend.permission_policy import (
        DEFAULT_APPROVAL_TOOLS,
        PERMISSION_MATRIX,
    )
    from backend.providers import CHAT_APPROVAL_TOOLS
    from backend.tools.feature_tools import FEATURE_TOOLS
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS
    from backend.tools.undo import undo_descriptor
    from backend.voice.session import is_sensitive_tool

    new = {"update_automation", "run_automation_now",
           "list_automation_runs", "list_extensions"}
    assert new <= {t.name for t in FEATURE_TOOLS}
    assert new <= BUILTIN_TOOL_NAMES
    assert new <= set(CHAT_AGENT_TOOLS)
    assert new <= set(TOOL_RESULT_SCHEMAS)
    assert TOOL_SURFACE["update_automation"] == "work.automations"
    assert TOOL_SURFACE["run_automation_now"] == "work.automations"
    assert TOOL_SURFACE["list_automation_runs"] == "work.automations"
    assert TOOL_SURFACE["list_extensions"] == "library.extensions"
    # Reads allow; edit/run ask everywhere it matters.
    assert PERMISSION_MATRIX["list_automation_runs"] == "allow"
    assert PERMISSION_MATRIX["list_extensions"] == "allow"
    assert PERMISSION_MATRIX["update_automation"] == "ask"
    assert PERMISSION_MATRIX["run_automation_now"] == "ask"
    assert {"update_automation",
            "run_automation_now"} <= DEFAULT_APPROVAL_TOOLS
    # Chat gate + voice tap-only for edit (possibly live) and
    # run-now (spend); reads run live.
    assert {"update_automation",
            "run_automation_now"} <= CHAT_APPROVAL_TOOLS
    assert "list_automation_runs" not in CHAT_APPROVAL_TOOLS
    assert "list_extensions" not in CHAT_APPROVAL_TOOLS
    assert is_sensitive_tool("update_automation")
    assert is_sensitive_tool("run_automation_now")
    assert not is_sensitive_tool("list_extensions")
    # Undo: edit is journal-only restore; a run honestly cannot
    # be undone.
    undo = undo_descriptor("update_automation", {"ok": True})
    assert undo["kind"] == "none" and "undo copy" in undo["reason"]
    undo = undo_descriptor(
        "update_automation",
        {"ok": True, "undo_journal_id": "abc123"})
    assert undo["path"] == "/undo/abc123"
    undo = undo_descriptor("run_automation_now", {"ok": True})
    assert undo["kind"] == "none"
    assert "cannot be undone" in undo["reason"]
    # Deterministic routing for weak models.
    for prompt, tool in (
            ("edit my morning automation", "update_automation"),
            ("run my morning automation now", "run_automation_now"),
            ("show automation history", "list_automation_runs"),
            ("which extensions are on", "list_extensions")):
        signals = detect_capability_signals(prompt, None, None)
        assert signals.get(f"explicit_{tool}"), (prompt, signals)
    # Eager JS: generic plain label + summary card, so new tools
    # need no per-tool entry (first-load headroom is 490 B).
    view = (_ROOT / "mainfiles/frontend/js/features/chat"
            / "message_view.js").read_text(encoding="utf-8")
    # P51B15-A: generic label splits _/- runs and upper-cases
    # acronyms (PDF/API/...), superseding replaceAll('_', ' ').
    assert r".replace(/[_-]+/g, ' ')" in view
    assert "data.undo || data.summary" in view
    # Later batches gave these plain explicit activity labels;
    # the generic fallback above still covers future tools.
    assert "run_automation_now: ['Running your automation'" in view
    assert "update_automation: ['Updating your automation'" in view


def test_update_automation_edit_undo_owner_scope(tmp_path,
                                                 monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    _auth(client, "p51_other")

    async def scenario():
        from backend.auth import tool_owner_id
        from backend.database import AsyncSessionLocal
        from backend.tools.feature_tools import (
            create_automation_handler,
            list_automations_handler,
            set_automation_enabled_handler,
            update_automation_handler,
        )
        from backend.undo_journal import UndoError, undo_entry

        assert "error" in await update_automation_handler("x",
                                                          name="y")
        uid = await _user_id()
        other = await _user_id("p51_other")
        token = tool_owner_id.set(uid)
        try:
            made = await create_automation_handler(
                name="Morning brief", trigger="daily@08:00",
                task="Summarise my day", action="chat",
                enabled=True)
            assert made["ok"], made
            auto_id = made["automation"]["id"]
            # Agent-created stays off even though enabled=true.
            assert made["automation"]["enabled"] is False

            # No change / no-op / bad trigger refuse, change nothing.
            assert "error" in await update_automation_handler(auto_id)
            noop = await update_automation_handler(
                auto_id, trigger="daily@08:00")
            assert "already how it is set" in noop["error"]
            bad = await update_automation_handler(
                auto_id, trigger="whenever")
            assert "error" in bad

            edited = await update_automation_handler(
                auto_id, name="Morning summary",
                trigger="weekdays@07:30",
                task="Summarise my day briefly")
            assert edited["ok"], edited
            assert edited["automation"]["name"] == "Morning summary"
            # The edit never turned it on.
            assert edited["automation"]["enabled"] is False
            assert "still off" in edited["summary"]
            assert edited["visible_action"]["surface_id"] == \
                "work.automations"
            assert edited["undo_journal_id"]

            # A newer edit makes the first undo refuse plainly.
            again = await update_automation_handler(
                auto_id, name="Morning digest")
            assert again["ok"]
            async with AsyncSessionLocal() as db:
                try:
                    await undo_entry(db, uid,
                                     edited["undo_journal_id"])
                    raise AssertionError("undo should refuse")
                except UndoError as exc:
                    assert "changed since" in str(exc)
            # Undoing the newest edit restores the previous state.
            async with AsyncSessionLocal() as db:
                undone = await undo_entry(
                    db, uid, again["undo_journal_id"])
            assert undone["ok"] and "still off" in undone["message"]
            listed = await list_automations_handler()
            row = listed["automations"][0]
            assert row["name"] == "Morning summary"
            assert row["trigger"] == "weekdays@07:30"
            assert row["enabled"] is False

            # Editing a live automation keeps it on (never flips).
            on = await set_automation_enabled_handler(auto_id, True)
            assert on["ok"] and on["automation"]["enabled"] is True
            live = await update_automation_handler(
                auto_id, trigger="weekdays@07:45")
            assert live["ok"] and live["automation"]["enabled"] is True
            assert "still on" in live["summary"]
        finally:
            tool_owner_id.reset(token)

        # Owner scope: the other account cannot edit it by id.
        token = tool_owner_id.set(other)
        try:
            stolen = await update_automation_handler(
                auto_id, name="Stolen")
            assert "not found" in stolen["error"]
        finally:
            tool_owner_id.reset(token)

    _run(scenario())


def test_run_now_exactly_once_and_history(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    _auth(client, "p51_other")

    async def scenario():
        from backend.auth import tool_owner_id
        from backend.database import AsyncSessionLocal
        from backend.models import AutomationRun
        from backend.tools.feature_tools import (
            create_automation_handler,
            list_automation_runs_handler,
            run_automation_now_handler,
            set_automation_enabled_handler,
        )

        assert "error" in await run_automation_now_handler("x")
        assert "error" in await list_automation_runs_handler("x")
        uid = await _user_id()
        other = await _user_id("p51_other")
        token = tool_owner_id.set(uid)
        try:
            made = await create_automation_handler(
                name="Hello note", trigger="daily@09:00",
                task="Hello from your automation", action="chat")
            assert made["ok"], made
            auto_id = made["automation"]["id"]

            # Agent draft is born off; owner switches it on.
            assert made["automation"]["enabled"] is False
            on = await set_automation_enabled_handler(auto_id, True)
            assert on["ok"], on
            empty = await list_automation_runs_handler(auto_id)
            assert empty["ok"] and empty["count"] == 0
            assert "has not run yet" in empty["summary"]

            ran = await run_automation_now_handler(
                auto_id, idempotency_key="p51-run-1")
            assert ran["ok"], ran
            assert ran["deduplicated"] is False
            assert ran["run"]["id"]
            assert ran["automation"]["enabled"] is True
            assert "cannot be undone" in ran["note"]

            # Same key: original result, no second run.
            replay = await run_automation_now_handler(
                auto_id, idempotency_key="p51-run-1")
            assert replay["ok"] and replay["deduplicated"] is True
            assert replay["run"]["id"] == ran["run"]["id"]
            history = await list_automation_runs_handler(auto_id)
            assert history["count"] == 1

            # A secret in stored detail never reaches the model.
            async with AsyncSessionLocal() as db:
                db.add(AutomationRun(
                    id="run-p51-secret", automation_id=auto_id,
                    user_id=uid, status="failed",
                    detail="provider said api_key=sk-live-123456789",
                    diff_text="token: abcdef123456"))
                await db.commit()
            history = await list_automation_runs_handler(auto_id)
            assert history["count"] == 2
            blob = str(history["runs"])
            assert "sk-live-123456789" not in blob
            assert "abcdef123456" not in blob
            assert "state_before" not in blob
        finally:
            tool_owner_id.reset(token)

        # Owner scope: no run, no history for another account.
        token = tool_owner_id.set(other)
        try:
            assert "not found" in (
                await run_automation_now_handler(auto_id))["error"]
            assert "not found" in (
                await list_automation_runs_handler(auto_id))["error"]
        finally:
            tool_owner_id.reset(token)

    _run(scenario())


def test_list_extensions_status(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)

    async def scenario():
        from backend.auth import tool_owner_id
        from backend.tools.feature_tools import (
            list_extensions_handler,
        )

        assert "error" in await list_extensions_handler()
        uid = await _user_id()
        token = tool_owner_id.set(uid)
        try:
            listed = await list_extensions_handler(limit=5)
            assert listed["ok"], listed
            assert listed["count"] == 5
            assert listed["total_matched"] >= 5
            assert listed["visible_action"]["surface_id"] == \
                "library.extensions"
            for row in listed["extensions"]:
                assert set(row) == {"name", "kind", "version",
                                    "description", "enabled"}
            tools = await list_extensions_handler(kind="tool",
                                                  limit=3)
            assert tools["ok"]
            assert all(r["kind"] == "tool"
                       for r in tools["extensions"])
            bad = await list_extensions_handler(kind="gadget")
            assert "kind must be one of" in bad["error"]
            none = await list_extensions_handler(
                query="zzz-no-such-extension-zzz")
            assert none["ok"] and none["total_matched"] == 0
        finally:
            tool_owner_id.reset(token)

    _run(scenario())
