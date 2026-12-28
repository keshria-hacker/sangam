"""P7-10 programmable automations: check-first, model only on change.

Covers weekday/weekend/@time schedules, declarative check validation,
baseline -> unchanged -> changed lifecycle (file + URL + threshold
edge-trigger), persisted state + run history with diffs, expiry,
run caps, the pre-spend budget gate, check failure honesty,
owner isolation, the due-automation tick, and reconciliation not
backfilling a notification for unchanged-only automations.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p710.db")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="p710_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _create(client, h, **over):
    payload = {"name": "watch", "trigger": "hourly", "action": "chat",
               "config": {"message": "Something changed"},
               "enabled": True}
    payload.update(over)
    r = client.post("/api/automations", json=payload, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _run(client, h, auto_id):
    return client.post(f"/api/automations/{auto_id}/run", headers=h)


def _runs(client, h, auto_id):
    r = client.get(f"/api/automations/{auto_id}/runs", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["runs"]


async def _db_rows(model):
    from backend.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return (await db.execute(select(model))).scalars().all()


# ---------------------------------------------------------------------------
# Schedules + validation (pure)
# ---------------------------------------------------------------------------

def test_weekday_weekend_and_time_schedules():
    from backend.automations import parse_schedule, validate_automation

    friday = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)  # Friday
    assert friday.weekday() == 4
    # Weekdays from Friday 10:00 -> Monday 10:00 (same time kept).
    assert parse_schedule("weekdays", friday) == \
        datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
    # Weekends from Friday -> Saturday.
    assert parse_schedule("weekends", friday) == \
        datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
    # Explicit time later today / already passed.
    assert parse_schedule("weekdays@18:30", friday) == \
        datetime(2026, 12, 11, 18, 30, tzinfo=UTC)
    assert parse_schedule("weekdays@09:00", friday) == \
        datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
    assert parse_schedule("daily@09:00", friday) == \
        datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
    assert parse_schedule("weekends@09:00", friday) == \
        datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
    # RAQ-E re-pin: "daily@9" is the daily 9am schedule in
    # plain spelling, like "daily 9am" already was.
    for ok in ("hourly", "daily", "weekly", "weekdays", "weekends@23:59",
               "0 9 * * 1", "daily@9"):
        assert validate_automation(ok, "chat") is None, ok
    for bad in ("weekdays@24:00", "weekday", "monthly"):
        assert validate_automation(bad, "chat") is not None, bad


def test_check_config_validation():
    from backend.automations import parse_expires_at, validate_check_config

    assert validate_check_config({}) is None
    assert validate_check_config({"check": {"kind": "url",
                                            "url": "https://x.test/"}}) is None
    assert validate_check_config({"check": {"kind": "shell"}})
    assert validate_check_config({"check": {"kind": "url", "url": "ftp://x"}})
    assert validate_check_config({"check": {"kind": "file"}})
    assert validate_check_config({"check": {"kind": "internal",
                                            "source": "secrets"}})
    assert validate_check_config({"check": {"kind": "file", "path": "a",
                                            "compare": "gt"}})
    assert validate_check_config({"check": {"kind": "file", "path": "a",
                                            "compare": "contains"}})
    assert validate_check_config({"check": {"kind": "file", "path": "a",
                                            "extract_regex": "("}})
    assert validate_check_config({"max_runs": 0})
    assert validate_check_config({"max_model_runs": "3"})
    # Plain date = end of that day UTC.
    assert parse_expires_at("2027-01-31") == \
        datetime(2027, 1, 31, 23, 59, 59, tzinfo=UTC)
    assert parse_expires_at(None) is None


# ---------------------------------------------------------------------------
# Check lifecycle
# ---------------------------------------------------------------------------

def test_file_check_baseline_unchanged_changed(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    watched = tmp_path / "watch.txt"
    watched.write_text("price 10\n", encoding="utf-8")
    auto_id = _create(client, h, config={
        "message": "Price moved",
        "check": {"kind": "file", "path": "watch.txt"}})

    r = _run(client, h, auto_id)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "baseline"
    assert r.json()["model_invoked"] is False

    r = _run(client, h, auto_id)
    assert r.json()["status"] == "unchanged"

    from backend.models import Chat, Notification
    assert asyncio.run(_db_rows(Chat)) == []  # nothing delivered
    assert asyncio.run(_db_rows(Notification)) == []  # nobody notified

    watched.write_text("price 12\n", encoding="utf-8")
    r = _run(client, h, auto_id)
    body = r.json()
    assert body["status"] == "changed" and body["changed"] is True
    assert "price 12" in body["diff"] and "price 10" in body["diff"]
    chats = asyncio.run(_db_rows(Chat))
    assert len(chats) == 1 and chats[0].id == body["chat_id"]
    notes = asyncio.run(_db_rows(Notification))
    assert len(notes) == 1 and notes[0].kind == "automation_changed"

    runs = _runs(client, h, auto_id)
    assert [x["status"] for x in runs] == ["changed", "unchanged", "baseline"]
    assert runs[0]["diff"] and runs[0]["model_invoked"] is False
    assert runs[0]["state_before"]["excerpt"] == "price 10\n"
    assert runs[0]["state_after"]["excerpt"] == "price 12\n"

    auto = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert auto["total_runs"] == 3 and auto["model_runs"] == 0
    assert auto["check_state"]["excerpt"] == "price 12\n"


def test_agent_check_model_only_on_change(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    (tmp_path / "w.txt").write_text("v1", encoding="utf-8")
    auto_id = _create(client, h, action="agent", config={
        "task": "Summarise the change", "model": "test::model",
        "check": {"kind": "file", "path": "w.txt"}})
    calls = []

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        calls.append(task)
        yield SimpleNamespace(kind="answer", content="done")  # P17: real run_agent answer kind

    with patch("backend.code_agent.run_agent", fake_run_agent):
        assert _run(client, h, auto_id).json()["status"] == "baseline"
        assert _run(client, h, auto_id).json()["status"] == "unchanged"
        assert calls == []  # no model spend without a change
        (tmp_path / "w.txt").write_text("v2", encoding="utf-8")
        body = _run(client, h, auto_id).json()
    assert body["status"] == "changed" and body["model_invoked"] is True
    assert len(calls) == 1 and "v2" in calls[0]  # diff handed to the model
    auto = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert auto["model_runs"] == 1 and auto["total_runs"] == 3


def test_threshold_check_is_edge_triggered(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    watched = tmp_path / "n.txt"
    watched.write_text("level 5", encoding="utf-8")
    auto_id = _create(client, h, config={
        "message": "Level high",
        "check": {"kind": "file", "path": "n.txt", "compare": "gt",
                  "threshold": 10, "extract_regex": r"level ([0-9.]+)"}})
    assert _run(client, h, auto_id).json()["status"] == "baseline"
    watched.write_text("level 20", encoding="utf-8")
    assert _run(client, h, auto_id).json()["status"] == "changed"
    watched.write_text("level 30", encoding="utf-8")  # still above: no repeat firing
    assert _run(client, h, auto_id).json()["status"] == "unchanged"
    watched.write_text("level 3", encoding="utf-8")
    assert _run(client, h, auto_id).json()["status"] == "unchanged"
    watched.write_text("level 15", encoding="utf-8")  # crosses again: fires again
    assert _run(client, h, auto_id).json()["status"] == "changed"


def test_url_check_and_fire_on_first(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _create(client, h, config={
        "message": "Page changed",
        "check": {"kind": "url", "url": "https://example.test/",
                  "fire_on_first": True}})

    async def fake_fetch(url):
        return "hello world", "text/plain"

    with patch("backend.ingest_url.fetch_page_text", fake_fetch):
        body = _run(client, h, auto_id).json()
        assert body["status"] == "changed"  # fire_on_first
        assert _run(client, h, auto_id).json()["status"] == "unchanged"


def test_check_failure_is_honest_and_state_not_advanced(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _create(client, h, config={
        "message": "x", "check": {"kind": "file", "path": "missing.txt"}})
    r = _run(client, h, auto_id)
    # P40-LOCAL-MODEL: recorded failure shape, not a generic 500.
    assert r.status_code == 200
    assert r.json()["ok"] is False
    runs = _runs(client, h, auto_id)
    assert runs[0]["status"] == "check_failed"
    assert "no such file" in runs[0]["detail"]
    auto = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert auto["check_state"] == {}
    # Path escaping the workspace is refused, not followed.
    escape_id = _create(client, h, name="escape", config={
        "message": "x", "check": {"kind": "file", "path": "../outside.txt"}})
    assert _run(client, h, escape_id).status_code == 200
    assert "inside the workspace" in _runs(client, h, escape_id)[0]["detail"]


# ---------------------------------------------------------------------------
# Expiry, caps, budget
# ---------------------------------------------------------------------------

def test_expiry_disables_instead_of_running(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    past = (datetime.now(UTC) - timedelta(days=1)).date().isoformat()
    r = client.post("/api/automations", json={
        "name": "x", "trigger": "daily", "action": "chat",
        "config": {"message": "m"}, "expires_at": past}, headers=h)
    assert r.status_code == 422

    future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    auto_id = _create(client, h, expires_at=future)
    auto = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert auto["expires_at"] and auto["expired"] is False

    async def _expire():
        from backend.database import AsyncSessionLocal
        from backend.models import Automation

        async with AsyncSessionLocal() as db:
            row = await db.get(Automation, auto_id)
            row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
            await db.commit()

    asyncio.run(_expire())
    body = _run(client, h, auto_id).json()
    assert body["status"] == "expired" and body["model_invoked"] is False
    auto = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert auto["enabled"] is False and auto["next_run"] is None
    assert auto["expired"] is True
    assert _runs(client, h, auto_id)[0]["status"] == "expired"


def test_run_cap_disables(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _create(client, h, config={"message": "m", "max_runs": 1})
    assert _run(client, h, auto_id).json()["status"] == "completed"
    auto = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert auto["enabled"] is False and auto["total_runs"] == 1
    # SB-02: the cap switched it off, and disabled means disabled —
    # run-now refuses instead of reporting a capped run.
    refused = _run(client, h, auto_id)
    assert refused.status_code == 409
    assert "switched off" in refused.json()["detail"]


def test_budget_gate_blocks_model_before_spend(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _create(client, h, action="agent", config={
        "task": "do work", "model": "test::model"})

    async def _seed_budget():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from backend.run_guardrails import RunBudget

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            db.add(RunBudget(id="budget-1", user_id=user.id, scope="global",
                             scope_id="", token_cap=100, spent_tokens=100,
                             hard_stop=True))
            await db.commit()

    asyncio.run(_seed_budget())
    calls = []

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        calls.append(task)
        yield SimpleNamespace(kind="answer", content="done")  # P17: real run_agent answer kind

    with patch("backend.code_agent.run_agent", fake_run_agent):
        body = _run(client, h, auto_id).json()
    assert body["ok"] is False and body["status"] == "budget_blocked"
    assert calls == []
    assert _runs(client, h, auto_id)[0]["status"] == "budget_blocked"


# ---------------------------------------------------------------------------
# Isolation, scheduler tick, reconciliation
# ---------------------------------------------------------------------------

def test_owner_isolation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    # Second account seeded directly (registration locks after first).
    import secrets as _secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = _secrets.token_hex(16)
            db.add(User(username="p710_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other_client = TestClient(client.app)
    other_client.__enter__()
    login = other_client.post("/api/auth/login", json={
        "username": "p710_other", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    other = {"Authorization": f"Bearer {data['access_token']}",
             "X-CSRF-Token": data["csrf_token"]}
    auto_id = _create(client, h)
    assert other_client.get(f"/api/automations/{auto_id}",
                            headers=other).status_code == 404
    assert other_client.get(f"/api/automations/{auto_id}/runs",
                            headers=other).status_code == 404
    assert _run(other_client, other, auto_id).status_code == 404
    assert other_client.get("/api/automations",
                            headers=other).json()["automations"] == []


def test_fire_due_automations_tick(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    due_id = _create(client, h, name="due")
    future_id = _create(client, h, name="future")
    broken_id = _create(client, h, name="broken", config={
        "message": "x", "check": {"kind": "file", "path": "nope.txt"}})

    async def _tick():
        from backend.automations import fire_due_automations
        from backend.database import AsyncSessionLocal
        from backend.models import Automation

        async with AsyncSessionLocal() as db:
            for auto_id, when in ((due_id, -1), (broken_id, -1),
                                  (future_id, 60)):
                row = await db.get(Automation, auto_id)
                row.next_run = datetime.now(UTC) + timedelta(minutes=when)
            await db.commit()
        async with AsyncSessionLocal() as db:
            return await fire_due_automations(db)

    results = asyncio.run(_tick())
    by_id = {r["automation_id"]: r for r in results}
    assert by_id[due_id]["ok"] is True
    assert by_id[broken_id]["ok"] is False  # failure does not stop the tick
    assert future_id not in by_id


def test_reconcile_skips_unchanged_only_automation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    (tmp_path / "w.txt").write_text("same", encoding="utf-8")
    auto_id = _create(client, h, config={
        "message": "m", "check": {"kind": "file", "path": "w.txt"}})
    assert _run(client, h, auto_id).json()["status"] == "baseline"

    async def _reconcile():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from backend.notifications import reconcile_scheduled_notifications

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            return await reconcile_scheduled_notifications(db, user.id)

    result = asyncio.run(_reconcile())
    assert result["backfilled"] == 0
    from backend.models import Notification
    assert asyncio.run(_db_rows(Notification)) == []
