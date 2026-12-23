"""P47-TELLING: proactive telling engine (REQ-C-V5 / REQ-I-16).

Deterministic, no model: importance, quiet hours, per-source
toggles, dedupe, acknowledgement, one re-tell escalation, spoken
rules, source collectors (approval/reminder/calendar/budget/job/
automation), what_needs_me(), briefing fed from the same queue, and
approval denial/approval interplay (a decided approval's telling
resolves instead of nagging).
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
        f"sqlite+aiosqlite:///{tmp_path / 'telling.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="tell_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    if r.status_code != 201:
        # Register is single-account; seed later accounts directly,
        # then log in for real (the P9 precedent).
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


async def _user_id(username="tell_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(User).where(
            User.username == username))).scalars().first()
        return row.id


def _run(coro):
    return asyncio.run(coro)


# --- pure rules -------------------------------------------------------------

def test_quiet_hours_windows():
    from backend.telling import in_quiet_hours, quiet_window, validate_prefs

    prefs = validate_prefs({"quiet_start": "22:00", "quiet_end": "07:00",
                            "timezone": "Asia/Kolkata"})
    # 23:30 IST = 18:00 UTC: inside; ends 07:00 IST = 01:30 UTC next day.
    inside, ends = quiet_window(prefs, datetime(2026, 12, 17, 18, 0))
    assert inside and ends == datetime(2026, 12, 18, 1, 30)
    # 12:00 IST = 06:30 UTC: outside.
    assert not in_quiet_hours(prefs, datetime(2026, 12, 17, 6, 30))
    # No quiet hours when both null; same-day window works.
    assert not in_quiet_hours(
        validate_prefs({"quiet_start": None, "quiet_end": None}),
        datetime(2026, 12, 17, 23, 0))
    day = validate_prefs({"quiet_start": "13:00", "quiet_end": "15:00"})
    assert in_quiet_hours(day, datetime(2026, 12, 17, 14, 0))
    assert not in_quiet_hours(day, datetime(2026, 12, 17, 15, 0))


def test_validate_prefs_refuses_bad_shapes():
    import pytest
    from backend.telling import validate_prefs

    for bad in ({"quiet_start": "25:00"}, {"quiet_start": "22:00", "quiet_end": None},
                {"timezone": "Nope/Zone"}, {"sources": {"email": True}},
                {"enabled": "yes"}, {"unknown": 1}, "nope"):
        with pytest.raises(ValueError):
            validate_prefs(bad)


# --- engine over HTTP + DB ---------------------------------------------------

def test_tell_dedupe_quiet_ack_and_escalation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = _run(_user_id())

    async def scenario():
        from backend.database import AsyncSessionLocal
        from backend.telling import (
            acknowledge,
            collect_sources,
            digest,
            save_prefs,
            tell,
        )

        async with AsyncSessionLocal() as db:
            await save_prefs(db, uid, {
                "quiet_start": "22:00", "quiet_end": "07:00",
                "timezone": "UTC", "speak_urgent": True})
            night = datetime(2026, 12, 17, 23, 0)
            event, created, _ = await tell(
                db, user_id=uid, source="job", importance="needs-you",
                title="Job failed", dedupe_key="job:1", now=night)
            assert created and event.deliver_after == datetime(2026, 12, 18, 7, 0)
            # Dedupe: same key bumps repeat count, no second row.
            again, created2, _ = await tell(
                db, user_id=uid, source="job", importance="needs-you",
                title="Job failed", dedupe_key="job:1", now=night)
            assert not created2 and again.id == event.id and again.repeat_count == 2
            # Urgent bypasses quiet for showing and is speakable.
            urgent, _, _ = await tell(
                db, user_id=uid, source="budget", importance="urgent",
                title="Budget cap reached", dedupe_key="budget:1", now=night)
            assert urgent.deliver_after == night
            await db.commit()

            payload = await digest(db, user_id=uid, now=night)
            assert payload["quiet_now"] is True
            assert payload["held_count"] == 1
            assert [e["title"] for e in payload["needs_you"]] == ["Budget cap reached"]
            assert "Budget cap reached" in payload["speak"]["text"]

            # Ack is idempotent and an acked telling never re-creates.
            await acknowledge(db, user_id=uid, event_id=urgent.id, now=night)
            await acknowledge(db, user_id=uid, event_id=urgent.id, now=night)
            _e, created3, _ = await tell(
                db, user_id=uid, source="budget", importance="urgent",
                title="Budget cap reached", dedupe_key="budget:1", now=night)
            assert not created3
            await db.commit()

            # Escalation: needs-you created 23:00, deliverable 07:00,
            # re-told once after 4h unacknowledged (11:00), never twice.
            morning = datetime(2026, 12, 18, 8, 0)
            await collect_sources(db, user_id=uid, now=morning)
            payload = await digest(db, user_id=uid, now=morning)
            assert payload["needs_you"][0]["escalated"] is False
            later = datetime(2026, 12, 18, 12, 0)
            await collect_sources(db, user_id=uid, now=later)
            payload = await digest(db, user_id=uid, now=later)
            assert payload["needs_you"][0]["escalated"] is True
            repeats = payload["needs_you"][0]["repeat_count"]
            await collect_sources(db, user_id=uid, now=later + timedelta(hours=9))
            payload = await digest(db, user_id=uid, now=later + timedelta(hours=9))
            assert payload["needs_you"][0]["repeat_count"] == repeats
            await db.commit()

    _run(scenario())

    # HTTP surface: settings round-trip survives a user-settings save.
    r = client.get("/api/telling/settings", headers=headers)
    assert r.status_code == 200 and r.json()["settings"]["speak_urgent"] is True
    assert "job" in r.json()["source_labels"]
    bad = client.put("/api/telling/settings", headers=headers,
                     json={"settings": {"quiet_start": "99:99"}})
    assert bad.status_code == 422
    ok = client.put("/api/telling/settings", headers=headers, json={"settings": {
        "quiet_start": None, "quiet_end": None, "timezone": "Asia/Kolkata",
        "sources": {"budget": False}}})
    assert ok.status_code == 200, ok.text
    assert ok.json()["settings"]["sources"]["budget"] is False
    assert ok.json()["settings"]["sources"]["job"] is True
    # Full-replace user settings must not wipe backend-owned telling prefs.
    client.put("/api/user/settings", headers=headers, json={"settings": {}})
    r = client.get("/api/telling/settings", headers=headers)
    assert r.json()["settings"]["timezone"] == "Asia/Kolkata"


def test_source_toggle_and_engine_off_suppress(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = _run(_user_id())

    async def scenario():
        from backend.database import AsyncSessionLocal
        from backend.telling import save_prefs, tell

        async with AsyncSessionLocal() as db:
            await save_prefs(db, uid, {"sources": {"job": False}})
            event, created, reason = await tell(
                db, user_id=uid, source="job", importance="info",
                title="Done", dedupe_key="job:off")
            assert event is None and not created and "switched off" in reason
            await save_prefs(db, uid, {"enabled": False})
            event, created, reason = await tell(
                db, user_id=uid, source="reminder", importance="needs-you",
                title="Due", dedupe_key="reminder:off")
            assert event is None and not created
            await db.commit()

    _run(scenario())


def test_collect_sources_and_what_needs_me(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = _run(_user_id())
    now = datetime.now(UTC).replace(tzinfo=None)

    async def seed():
        from backend.calendar_models import CalendarEvent
        from backend.database import AsyncSessionLocal
        from backend.life_models import LifeEntry
        from backend.notifications import record_notification
        from backend.telling import save_prefs

        async with AsyncSessionLocal() as db:
            await save_prefs(db, uid, {"quiet_start": None, "quiet_end": None,
                                       "timezone": "UTC"})
            db.add(LifeEntry(user_id=uid, kind="reminder", title="Call bank",
                             note="Ask about the card",
                             due_at=now - timedelta(minutes=5)))
            db.add(CalendarEvent(
                user_id=uid, title="Dentist", location="Clinic",
                starts_at=now + timedelta(minutes=30),
                ends_at=now + timedelta(minutes=90), timezone="UTC"))
            # Job failure + automation done via the notification hook.
            await record_notification(
                db, user_id=uid, dedup_key="workflow:w1:r1",
                kind="workflow_failed", title="Workflow Report failed",
                body="boom", source_type="workflow", source_id="w1",
                deliver=False)
            await record_notification(
                db, user_id=uid, dedup_key="automation:a1:run:r2",
                kind="automation_completed", title="Automation Backup finished",
                body="done", source_type="automation", source_id="a1",
                deliver=False)
            await db.commit()

    _run(seed())
    r = client.post("/api/telling/collect", headers=headers, json={})
    assert r.status_code == 200, r.text
    data = r.json()
    titles = [e["title"] for e in data["needs_you"]]
    assert any("Call bank" in t for t in titles)
    assert any("Dentist" in t for t in titles)
    assert any("Report failed" in t for t in titles)
    assert any("Backup finished" in e["title"] for e in data["info"])
    # Collect again: dedupe, nothing new.
    again = client.post("/api/telling/collect", headers=headers, json={}).json()
    assert sum(v for k, v in again["collected"].items() if k != "resolved") == 0

    needs = client.get("/api/telling/what-needs-me", headers=headers).json()
    assert needs["counts"]["reminders"] == 1
    assert needs["counts"]["deadlines"] == 1
    assert needs["counts"]["failures"] >= 1
    assert "Call bank" in needs["summary"]

    # Ack one, dismiss info, spoken marking.
    event_id = data["needs_you"][0]["id"]
    ack = client.post(f"/api/telling/{event_id}/ack", headers=headers, json={})
    assert ack.status_code == 200 and ack.json()["event"]["status"] == "acknowledged"
    assert client.post("/api/telling/nope/ack", headers=headers,
                       json={}).status_code == 404
    dismissed = client.post("/api/telling/ack-all", headers=headers,
                            json={"importance": "info"})
    assert dismissed.json()["acknowledged"] == 1
    spoken = client.post("/api/telling/spoken", headers=headers,
                         json={"event_ids": [event_id]})
    assert spoken.json()["marked"] == 1


def test_approval_telling_resolves_on_decision(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = _run(_user_id())

    async def scenario():
        from backend.agent_runtime.approval import CHANNEL
        from backend.database import AsyncSessionLocal
        from backend.telling import collect_sources, digest, save_prefs

        item = CHANNEL.defer("run-1", "write_file", {"path": "x.txt"},
                             owner_id=uid)
        try:
            async with AsyncSessionLocal() as db:
                await save_prefs(db, uid, {"quiet_start": None,
                                           "quiet_end": None})
                counts = await collect_sources(db, user_id=uid)
                assert counts["approval"] == 1
                payload = await digest(db, user_id=uid)
                assert any(e["source"] == "approval"
                           for e in payload["needs_you"])
                await db.commit()
                # Denial: the telling resolves, never nags again.
                result = CHANNEL.decide(item.id, False, source="chat",
                                        owner_id=uid, filter_owner=True)
                assert result["ok"] and result["status"] == "denied"
                counts = await collect_sources(db, user_id=uid)
                assert counts["resolved"] == 1
                payload = await digest(db, user_id=uid)
                assert not any(e["source"] == "approval"
                               for e in payload["needs_you"])
                await db.commit()
                # Approval path: a fresh approval, allowed, also resolves.
                item2 = CHANNEL.defer("run-2", "run_bash", {"cmd": "ls"},
                                      owner_id=uid)
                await collect_sources(db, user_id=uid)
                await db.commit()
                assert CHANNEL.decide(item2.id, True, source="chat",
                                      owner_id=uid, filter_owner=True)["ok"]
                counts = await collect_sources(db, user_id=uid)
                assert counts["resolved"] == 1
                await db.commit()
        finally:
            CHANNEL._items.pop(item.id, None)

    _run(scenario())
    needs = client.get("/api/telling/what-needs-me", headers=headers).json()
    assert needs["counts"]["approvals"] == 0


def test_budget_warning_and_briefing_and_tool(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = _run(_user_id())

    async def scenario():
        from backend.budgets import save_policy
        from backend.database import AsyncSessionLocal
        from backend.models import Notification
        from backend.telling import collect_sources, digest, save_prefs

        async with AsyncSessionLocal() as db:
            await save_prefs(db, uid, {"quiet_start": None, "quiet_end": None})
            await save_policy(db, uid, {"daily_soft_usd": 0.0,
                                        "daily_hard_usd": 0.01})
            # Spend is zero; a zero soft cap is "no cap", so no warning
            # yet. Seed spend via the ledger the budget code reads.
            from backend.budget_models import UsageLedgerEntry

            db.add(UsageLedgerEntry(user_id=uid, modality="chat",
                                    provider="test", model="m",
                                    estimated_cost_usd=0.02))
            await db.commit()
            counts = await collect_sources(db, user_id=uid)
            assert counts["budget"] == 1, counts
            payload = await digest(db, user_id=uid)
            budget = [e for e in payload["needs_you"] if e["source"] == "budget"]
            assert budget and budget[0]["importance"] == "urgent"
            await db.commit()
            # Notification hook: a live recording queues a telling.
            from backend.notifications import record_notification

            await record_notification(
                db, user_id=uid, dedup_key="automation:a9:run:r9",
                kind="automation_failed", title="Automation Nightly failed",
                body="nope", source_type="automation", source_id="a9",
                deliver=True)
            await db.commit()
            payload = await digest(db, user_id=uid)
            assert any("Nightly failed" in e["title"]
                       for e in payload["needs_you"])
            notes = (await db.execute(select(Notification))).scalars().all()
            assert notes  # inbox row still the guarantee

    _run(scenario())

    # Daily brief + briefing automation are fed from the same queue.
    brief = client.get("/api/briefing/today?timezone=UTC", headers=headers)
    assert brief.status_code == 200, brief.text
    assert brief.json()["telling"]["count"] >= 1
    assert "budget" in brief.json()["telling"]["summary"].lower() or \
        "Nightly" in brief.json()["telling"]["summary"]

    created = client.post("/api/automations", json={
        "name": "Morning telling", "trigger": "daily@09:00", "enabled": True,
        "action": "briefing", "config": {"include": ["telling"]}},
        headers=headers)
    assert created.status_code == 201, created.text
    auto_id = created.json()["id"]
    run = client.post(f"/api/automations/{auto_id}/run", headers=headers)
    assert run.status_code == 200, run.text
    deliveries = client.get(f"/api/automations/{auto_id}/briefings",
                            headers=headers).json()
    assert "What needs you:" in deliveries["briefings"][0]["content"]

    # Agent tool: registered, allow-tier, owner-scoped, plain summary.
    from backend.permission_policy import PERMISSION_MATRIX
    from backend.tools.registry import registry

    assert PERMISSION_MATRIX["what_needs_me"] == "allow"
    assert registry.get("what_needs_me") is not None

    async def tool_scenario():
        from backend.auth import tool_owner_id
        from backend.tools.feature_tools import what_needs_me_handler

        assert (await what_needs_me_handler())["error"]
        token = tool_owner_id.set(uid)
        try:
            payload = await what_needs_me_handler()
        finally:
            tool_owner_id.reset(token)
        assert payload["ok"] and "summary" in payload

    _run(tool_scenario())


def test_spoken_rules_voice_session(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = _run(_user_id())

    async def scenario():
        import json

        from backend.database import AsyncSessionLocal
        from backend.models import UserPreference
        from backend.telling import digest, save_prefs, tell

        async with AsyncSessionLocal() as db:
            await save_prefs(db, uid, {"quiet_start": None, "quiet_end": None})
            await tell(db, user_id=uid, source="job", importance="needs-you",
                       title="Job failed", dedupe_key="job:voice")
            await tell(db, user_id=uid, source="job", importance="info",
                       title="Job done", dedupe_key="job:info")
            await db.commit()
            # No voice session, speak_urgent off: silent.
            payload = await digest(db, user_id=uid)
            assert payload["speak"]["text"] == ""
            # Voice session active (voiceAutoSpeak): needs-you spoken,
            # info never spoken.
            pref = await db.get(UserPreference, uid)
            blob = json.loads(pref.settings_json)
            blob["voiceAutoSpeak"] = True
            pref.settings_json = json.dumps(blob)
            await db.commit()
            payload = await digest(db, user_id=uid)
            assert "Job failed" in payload["speak"]["text"]
            assert "Job done" not in payload["speak"]["text"]
            await db.commit()

    _run(scenario())


def test_owner_isolation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers_a = _auth(client, "tell_a")
    headers_b = _auth(client, "tell_b")
    uid_a = _run(_user_id("tell_a"))

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.telling import save_prefs, tell

        async with AsyncSessionLocal() as db:
            await save_prefs(db, uid_a, {"quiet_start": None, "quiet_end": None})
            await tell(db, user_id=uid_a, source="job", importance="urgent",
                       title="A only", dedupe_key="job:a")
            await db.commit()

    _run(seed())
    mine = client.get("/api/telling", headers=headers_a).json()
    theirs = client.get("/api/telling", headers=headers_b).json()
    assert any(e["title"] == "A only" for e in mine["needs_you"])
    assert not any(e["title"] == "A only" for e in theirs["needs_you"])
    event_id = mine["needs_you"][0]["id"]
    assert client.post(f"/api/telling/{event_id}/ack", headers=headers_b,
                       json={}).status_code == 404
