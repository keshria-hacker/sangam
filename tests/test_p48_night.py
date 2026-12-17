"""P48-NIGHT: overnight queue + morning report (REQ-I).

Pinned tasks only, inside explicit caps: agent items need a budget
cap, deterministic kinds spend nothing, the runner claims exactly
once through the existing automation executor (budget gate, run
history, approval tiers unchanged), quiet hours hold default-timed
items and the morning telling, and the report tells done / failed /
needs-you through the P47 telling queue. No other vendor's quota is
used or claimed.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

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


def _run(coro):
    return asyncio.run(coro)


# --- pure rules -------------------------------------------------------------

def test_prefs_and_tonight_rules():
    from zoneinfo import ZoneInfo

    import pytest
    from backend.night import default_run_after, night_date_for, validate_prefs
    from backend.telling import validate_prefs as telling_prefs

    prefs = validate_prefs({})
    assert prefs["max_items_per_night"] == 6
    assert prefs["max_budget_usd_per_item"] <= prefs["max_budget_usd_per_night"]
    for bad in ({"max_items_per_night": 0}, {"max_items_per_night": 25},
                {"max_budget_usd_per_item": -1},
                {"max_budget_usd_per_item": float("nan")},
                {"max_budget_usd_per_item": 5,
                 "max_budget_usd_per_night": 2},
                {"enabled": "yes"}, {"unknown": 1}, "nope"):
        with pytest.raises(ValueError):
            validate_prefs(bad)

    kolkata = ZoneInfo("Asia/Kolkata")
    # 23:30 IST belongs to tonight; 02:00 IST to last evening.
    assert night_date_for(datetime(2026, 12, 17, 18, 0), kolkata) == "2026-12-17"
    assert night_date_for(datetime(2026, 12, 17, 20, 30), kolkata) == "2026-12-17"
    tp = telling_prefs({"quiet_start": "22:00", "quiet_end": "07:00",
                        "timezone": "Asia/Kolkata"})
    # 20:00 IST (14:30 UTC): starts 22:00 IST = 16:30 UTC today.
    assert default_run_after(tp, datetime(2026, 12, 17, 14, 30)) == \
        datetime(2026, 12, 17, 16, 30)
    # 23:00 IST: already quiet, due now.
    assert default_run_after(tp, datetime(2026, 12, 17, 17, 30)) == \
        datetime(2026, 12, 17, 17, 30)


# --- queue rules over HTTP ---------------------------------------------------

def test_queue_rules_caps_dedupe_cancel_owner(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    # Agent without an explicit cap: refused, plainly.
    r = client.post("/api/night/queue", headers=headers, json={
        "kind": "agent", "title": "Research", "task": "Research X"})
    assert r.status_code == 422 and "budget cap" in r.json()["detail"]
    # Cap above the per-item ceiling: refused.
    r = client.post("/api/night/queue", headers=headers, json={
        "kind": "agent", "title": "Research", "task": "Research X",
        "budget_usd_cap": 99})
    assert r.status_code == 422 and "per-item" in r.json()["detail"]
    # Deterministic kind with a cap: refused (it spends nothing).
    r = client.post("/api/night/queue", headers=headers, json={
        "kind": "briefing", "title": "Brief", "budget_usd_cap": 1})
    assert r.status_code == 422 and "no model call" in r.json()["detail"]
    # Unknown kind / empty task refused.
    assert client.post("/api/night/queue", headers=headers, json={
        "kind": "shell", "title": "x"}).status_code == 422
    assert client.post("/api/night/queue", headers=headers, json={
        "kind": "agent", "title": "x", "budget_usd_cap": 0.5}
    ).status_code == 422

    r = client.post("/api/night/queue", headers=headers, json={
        "kind": "agent", "title": "Research X", "task": "Research X",
        "budget_usd_cap": 0.5, "dedupe_key": "research-x"})
    assert r.status_code == 200, r.text
    item = r.json()["item"]
    assert r.json()["created"] is True and item["status"] == "queued"
    assert item["budget_usd_cap"] == 0.5
    # Same dedupe key: same item, no duplicate.
    r2 = client.post("/api/night/queue", headers=headers, json={
        "kind": "agent", "title": "Research X again", "task": "Research X",
        "budget_usd_cap": 0.5, "dedupe_key": "research-x"})
    assert r2.json()["created"] is False
    assert r2.json()["item"]["id"] == item["id"]

    # Settings round-trip + strict validation.
    r = client.put("/api/night/settings", headers=headers, json={
        "settings": {"max_items_per_night": 2}})
    assert r.status_code == 200
    assert r.json()["settings"]["max_items_per_night"] == 2
    assert client.put("/api/night/settings", headers=headers, json={
        "settings": {"max_items_per_night": 0}}).status_code == 422
    # Second item fits, third hits the nightly item cap.
    assert client.post("/api/night/queue", headers=headers, json={
        "kind": "chat", "title": "Note", "task": "hello morning"}
    ).status_code == 200
    r = client.post("/api/night/queue", headers=headers, json={
        "kind": "chat", "title": "One too many", "task": "x"})
    assert r.status_code == 422 and "cap" in r.json()["detail"]

    # Cancel frees the slot; cancel is idempotent.
    r = client.post(f"/api/night/queue/{item['id']}/cancel",
                    headers=headers)
    assert r.json()["item"]["status"] == "cancelled"
    assert client.post(f"/api/night/queue/{item['id']}/cancel",
                       headers=headers).status_code == 200
    assert client.post("/api/night/queue", headers=headers, json={
        "kind": "chat", "title": "Now fits", "task": "x"}).status_code == 200

    # Owner isolation: another account sees an empty queue and
    # cannot cancel or read the first account's items.
    other = _auth(client, "night_other")
    assert client.get("/api/night/queue", headers=other).json()["items"] == []
    assert client.post(f"/api/night/queue/{item['id']}/cancel",
                       headers=other).status_code == 404
    report = client.get("/api/night/report", headers=other).json()["report"]
    assert report["counts"]["done"] == 0


# --- runner: exactly once, quiet hold, caps, failure plain -------------------

def test_runner_deterministic_exactly_once_and_quiet_hold(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = _run(_user_id())
    evening = datetime(2026, 12, 17, 23, 0)  # UTC, inside default quiet

    async def scenario():
        from backend.database import AsyncSessionLocal
        from backend.models import AutomationRun, Chat
        from backend.night import queue_item, run_due
        from backend.telling import save_prefs as save_telling

        async with AsyncSessionLocal() as db:
            await save_telling(db, uid, {"quiet_start": "22:00",
                                         "quiet_end": "07:00",
                                         "timezone": "UTC"})
            item, _ = await queue_item(
                db, user_id=uid, kind="chat", title="Morning note",
                task="Good morning", now=evening - timedelta(hours=3))
            await db.commit()
            # Due at quiet start; a tick before that runs nothing.
            early = await run_due(db, now=evening - timedelta(hours=2),
                                  user_id=uid)
            assert early["ran"] == []
            tick = await run_due(db, now=evening, user_id=uid)
            assert [r["status"] for r in tick["ran"]] == ["done"], tick
            # Exactly once: a second tick runs nothing, one run row.
            again = await run_due(db, now=evening, user_id=uid)
            assert again["ran"] == []
            runs = (await db.execute(select(AutomationRun))).scalars().all()
            assert len(runs) == 1 and runs[0].status == "completed"
            assert runs[0].model_invoked is False
            chats = (await db.execute(select(Chat).where(
                Chat.owner_id == uid))).scalars().all()
            assert any("Automation: Night:" in (c.title or "") for c in chats)

            # Quiet hold: a default-timed item that became due but is
            # ticked in daytime waits; force (user present) runs it.
            held_item, _ = await queue_item(
                db, user_id=uid, kind="chat", title="Held note",
                task="held", now=evening)
            await db.commit()
            daytime = datetime(2026, 12, 18, 12, 0)
            tick = await run_due(db, now=daytime, user_id=uid)
            assert tick["ran"] == [] and tick["held_for_quiet_hours"] == 1
            tick = await run_due(db, now=daytime, user_id=uid, force=True)
            assert [r["status"] for r in tick["ran"]] == ["done"]
            return item.id, held_item.id

    _run(scenario())


def test_runner_agent_cap_approval_and_failure(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = _run(_user_id())
    evening = datetime(2026, 12, 17, 23, 0)

    calls = []

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5, **kwargs):
        calls.append(task)
        if "needs approval" in task:
            from backend.agent_runtime.approval import CHANNEL
            CHANNEL.defer("", "delete_note", args={"note_id": "n1"},
                          owner_id=user_id)
        yield SimpleNamespace(kind="answer", content="Done the research.")

    monkeypatch.setattr("backend.code_agent.run_agent", fake_run_agent)

    async def scenario():
        from backend.database import AsyncSessionLocal
        from backend.models import Automation
        from backend.night import morning_report, queue_item, run_due, save_prefs
        from backend.telling import save_prefs as save_telling
        from backend.telling_models import TellingEvent

        async with AsyncSessionLocal() as db:
            await save_telling(db, uid, {"timezone": "UTC"})
            # Per-night ceiling $1: two $0.60 agent items queue, but
            # only the first may start; the second is needs-you.
            await save_prefs(db, uid, {"max_budget_usd_per_night": 1.0,
                                       "max_budget_usd_per_item": 1.0})
            first, _ = await queue_item(
                db, user_id=uid, kind="agent", title="First",
                task="Research A", budget_usd_cap=0.6,
                model="ollama::qwen2.5:0.5b", now=evening)
            second, _ = await queue_item(
                db, user_id=uid, kind="agent", title="Second",
                task="Research B", budget_usd_cap=0.6,
                model="ollama::qwen2.5:0.5b", now=evening)
            third, _ = await queue_item(
                db, user_id=uid, kind="agent", title="Approval one",
                task="This needs approval to delete", budget_usd_cap=0.1,
                model="ollama::qwen2.5:0.5b", now=evening,
                run_after=evening + timedelta(days=1))
            await db.commit()
            tick = await run_due(db, now=evening, user_id=uid)
            by_title = {r["title"]: r["status"] for r in tick["ran"]}
            assert by_title == {"First": "done", "Second": "needs_you"}, tick
            assert len(calls) == 1 and "Night task" in calls[0]
            # The one-shot automation carried the approved cap.
            auto = (await db.execute(select(Automation).where(
                Automation.name == "Night: First"))).scalars().first()
            assert auto is not None and auto.enabled is False
            assert '"budget_usd_per_run": 0.6' in auto.config_json
            assert '"max_runs": 1' in auto.config_json

            # Morning report + telling (held until quiet ends).
            report = await morning_report(
                db, user_id=uid, night_date=first.night_date,
                now=evening + timedelta(hours=1), tell_user=True)
            await db.commit()
            assert report["counts"]["done"] == 1
            assert report["counts"]["needs_you"] == 1
            assert report["budget"]["cap_committed_usd"] == 0.6
            assert "does not use" in report["budget"]["note"]
            events = (await db.execute(select(TellingEvent).where(
                TellingEvent.source == "night"))).scalars().all()
            assert len(events) == 1
            assert events[0].importance == "needs-you"
            assert events[0].deliver_after > evening  # held by quiet

            # Approval at night: reported needs-you, never auto-approved.
            tick = await run_due(db, now=evening + timedelta(days=1),
                                 user_id=uid)
            assert [(r["title"], r["status"]) for r in tick["ran"]] == \
                [("Approval one", "needs_you")], tick
            assert "approval" in tick["ran"][0]["detail"]
            from backend.agent_runtime.approval import CHANNEL
            pending = CHANNEL.pending(owner_id=uid, filter_owner=True)
            assert [p.tool for p in pending] == ["delete_note"]
            for entry in pending:
                CHANNEL.decide(entry.id, False, owner_id=uid,
                               filter_owner=True)
            return first.id, second.id, third.id

    _run(scenario())


def test_runner_failure_plain_and_stale_recovery(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = _run(_user_id())
    evening = datetime(2026, 12, 17, 23, 0)

    async def scenario():
        from backend.database import AsyncSessionLocal
        from backend.night import morning_report, queue_item, run_due
        from backend.night_models import NightItem
        from backend.telling import save_prefs as save_telling

        async with AsyncSessionLocal() as db:
            await save_telling(db, uid, {"timezone": "UTC"})
            # No model configured/named: plain failure, no fake done.
            item, _ = await queue_item(
                db, user_id=uid, kind="agent", title="No model",
                task="Do a thing", budget_usd_cap=0.5, now=evening)
            stale, _ = await queue_item(
                db, user_id=uid, kind="chat", title="Crashed",
                task="x", now=evening,
                run_after=evening + timedelta(days=2))
            stale.status = "running"
            stale.started_at = evening - timedelta(hours=5)
            await db.commit()
            tick = await run_due(db, now=evening, user_id=uid)
            assert tick["recovered_interrupted"] == 1
            assert [(r["title"], r["status"]) for r in tick["ran"]] == \
                [("No model", "failed")], tick
            assert "did not finish" in tick["ran"][0]["detail"] or \
                "No model" in tick["ran"][0]["detail"]
            rows = {r.title: r.status for r in (await db.execute(
                select(NightItem).where(NightItem.user_id == uid)
            )).scalars().all()}
            assert rows == {"No model": "failed", "Crashed": "interrupted"}
            report = await morning_report(
                db, user_id=uid, night_date=item.night_date, now=evening)
            await db.commit()
            assert report["counts"]["failed"] == 1
            assert "did not finish" in report["summary"]
            return item.id

    _run(scenario())


# --- tools -------------------------------------------------------------------

def test_tools_registered_gated_and_live(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = _run(_user_id())

    from backend.capability_manifest import TOOL_SURFACE
    from backend.capability_orchestration import BUILTIN_TOOL_NAMES
    from backend.code_agent import CHAT_AGENT_TOOLS
    from backend.permission_policy import DEFAULT_APPROVAL_TOOLS, PERMISSION_MATRIX
    from backend.providers import CHAT_APPROVAL_TOOLS
    from backend.tools.feature_tools import FEATURE_TOOLS
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS
    from backend.tools.undo import undo_descriptor
    from backend.voice.session import is_sensitive_tool

    names = {t.name for t in FEATURE_TOOLS}
    assert {"queue_for_night", "night_report"} <= names
    assert PERMISSION_MATRIX["queue_for_night"] == "ask"
    assert PERMISSION_MATRIX["night_report"] == "allow"
    assert "queue_for_night" in DEFAULT_APPROVAL_TOOLS
    assert "queue_for_night" in CHAT_APPROVAL_TOOLS
    assert is_sensitive_tool("queue_for_night")  # tap-only in voice
    assert TOOL_SURFACE["queue_for_night"] == "work.night"  # P49-NIGHT surface
    assert {"queue_for_night", "night_report"} <= BUILTIN_TOOL_NAMES
    assert {"queue_for_night", "night_report"} <= set(CHAT_AGENT_TOOLS)
    assert {"queue_for_night", "night_report"} <= set(TOOL_RESULT_SCHEMAS)
    undo = undo_descriptor("queue_for_night",
                           {"ok": True, "item": {"id": "abc123"}})
    assert undo["path"] == "/night/queue/abc123/cancel"
    assert undo["method"] == "POST"

    async def scenario():
        from backend.auth import tool_owner_id
        from backend.tools.feature_tools import night_report_handler, queue_for_night_handler

        # No owner: honest refusal, no silent write.
        assert "error" in await queue_for_night_handler(
            title="x", task="y", budget_usd_cap=0.5)
        token = tool_owner_id.set(uid)
        try:
            refused = await queue_for_night_handler(title="x", task="y")
            assert "budget cap" in refused["error"]
            queued = await queue_for_night_handler(
                title="Brief me", kind="briefing")
            assert queued["ok"] and queued["item"]["status"] == "queued"
            report = await night_report_handler()
            assert report["ok"] and report["counts"]["queued"] == 1
        finally:
            tool_owner_id.reset(token)

    _run(scenario())
    # Deterministic intent routing for weak models.
    from backend.capability_orchestration import detect_capability_signals

    signals = detect_capability_signals(
        "queue this for tonight while i sleep", None, None)
    assert signals.get("explicit_queue_for_night")
    signals = detect_capability_signals("morning report please", None, None)
    assert signals.get("explicit_night_report")
