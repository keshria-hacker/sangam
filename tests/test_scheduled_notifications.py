"""Scheduled-task notification delivery guarantees (SG-0647, D-SN-6–D-SN-11).

The guarantee: every scheduled-task execution records exactly one
``notifications`` row AND one ``security_audit`` row
(``notification.recorded``) in the same transaction as the run's
terminal state — even when the run fails, the worker restarts, or
delivery is retried. A dedup key makes retries a no-op, and
``POST /notifications/reconcile`` is the retry path for anything lost
or predating recording.

API tests use the sync TestClient pattern from
test_workflow_task_controls.py; DB seeding/counting goes through
AsyncSessionLocal in asyncio.run, the same file DB.
"""
from __future__ import annotations

import asyncio
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from unittest.mock import patch

from sqlalchemy import select


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sn-notifs.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="sn_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username="sn_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(User).where(User.username == username))).scalars().first()
        return row.id


async def _count_notes(audit_action=None):
    """(notifications, audit rows for action) — audit_action None counts all audit rows."""
    from backend.database import AsyncSessionLocal
    from backend.models import Notification
    from backend.security_guardrails import SecurityAudit

    async with AsyncSessionLocal() as db:
        notes = (await db.execute(select(Notification))).scalars().all()
        query = select(SecurityAudit)
        if audit_action is not None:
            query = query.where(SecurityAudit.action == audit_action)
        audits = (await db.execute(query)).scalars().all()
        return notes, audits


def _make_automation(client, h, action, name="sn auto", config=None):
    r = client.post("/api/automations", json={
        "name": name, "trigger": "daily", "action": action,
        "config": config or {}, "enabled": True,
    }, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ---------------------------------------------------------------------------
# Automation runs: success and failure both record exactly once
# ---------------------------------------------------------------------------

def test_automation_chat_run_records_notification_and_audit(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h, "chat", config={"message": "Hello"})  # P18: empty chat message is a recorded failure, not fake success

    r = client.post(f"/api/automations/{auto_id}/run", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["recipient"] is None
    assert body["recipient_note"] == "no provider call"
    run_id = body["run_id"]

    notes, run_audits = asyncio.run(_count_notes("automation.run"))
    assert len(notes) == 1
    assert notes[0].kind == "automation_completed"
    assert notes[0].source_type == "automation" and notes[0].source_id == auto_id
    assert notes[0].run_id == run_id
    assert notes[0].dedup_key == f"automation:{auto_id}:run:{run_id}"
    assert notes[0].read is False
    assert len(run_audits) == 1
    assert run_audits[0].run_id == run_id
    _, recorded = asyncio.run(_count_notes("notification.recorded"))
    assert len(recorded) == 1

    # The inbox serves the row; marking it read sticks.
    listed = client.get("/api/notifications", headers=h).json()["notifications"]
    assert len(listed) == 1 and listed[0]["id"] == notes[0].id
    assert listed[0]["kind"] == "automation_completed"
    r = client.post(f"/api/notifications/{notes[0].id}/read", headers=h)
    assert r.status_code == 200 and r.json()["ok"] is True
    assert client.get("/api/notifications?unread_only=true", headers=h).json()["notifications"] == []


def test_automation_agent_failure_still_records_notification(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h, "agent",
                               config={"task": "do the thing", "model": "ollama::fixture-model"})

    async def _boom(*args, **kwargs):
        raise RuntimeError("boom from fixture agent")
        yield  # unreachable — makes this an async generator

    with patch("backend.code_agent.run_agent", _boom):
        r = client.post(f"/api/automations/{auto_id}/run", headers=h)
    # The route surfaces the recorded failure plainly (200,
    # ok=false, P40-LOCAL-MODEL); the notification must already
    # be committed by then.
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is False
    assert "boom from fixture agent" in r.json()["detail"]

    notes, run_audits = asyncio.run(_count_notes("automation.run"))
    assert len(notes) == 1
    assert notes[0].kind == "automation_failed"
    # P51B127-A: raw failure detail no longer rides in the
    # stored notification body; plain next step instead.
    assert "boom from fixture agent" not in notes[0].body
    assert "Open the automation" in notes[0].body
    assert len(run_audits) == 1
    assert "ollama::fixture-model (ollama)" in run_audits[0].summary
    _, recorded = asyncio.run(_count_notes("notification.recorded"))
    assert len(recorded) == 1


# ---------------------------------------------------------------------------
# Dedup: the same execution key never records twice
# ---------------------------------------------------------------------------

def test_record_notification_dedup_is_idempotent(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = asyncio.run(_user_id())

    async def _record_twice():
        from backend.database import AsyncSessionLocal
        from backend.notifications import record_notification

        async with AsyncSessionLocal() as db:
            first = await record_notification(
                db, user_id=uid, dedup_key="sn:test:dup:1",
                kind="automation_completed", title="Dup",
                source_type="automation", source_id="auto-x", run_id="run-1")
            await db.commit()
            second = await record_notification(
                db, user_id=uid, dedup_key="sn:test:dup:1",
                kind="automation_completed", title="Dup",
                source_type="automation", source_id="auto-x", run_id="run-1")
            await db.commit()
            return first, second

    first, second = asyncio.run(_record_twice())
    assert first is not None and second is not None
    assert first.id == second.id
    notes, recorded = asyncio.run(_count_notes("notification.recorded"))
    assert len(notes) == 1
    assert len(recorded) == 1


# ---------------------------------------------------------------------------
# Restart: a run left "running" is interrupted AND notified, once
# ---------------------------------------------------------------------------

def test_restart_recovery_records_one_attention_notification(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())

    async def _seed_running():
        from backend.database import AsyncSessionLocal
        from backend.models import Workflow, WorkflowRun

        async with AsyncSessionLocal() as db:
            db.add(Workflow(id="wf-sn-restart", user_id=uid, name="Nightly",
                            definition_json="{}", trigger="daily"))
            db.add(WorkflowRun(id="wfr-sn-restart", workflow_id="wf-sn-restart",
                               user_id=uid, status="running",
                               started_at=datetime.now(UTC)))
            await db.commit()

    asyncio.run(_seed_running())

    from backend.workflows import reconcile_interrupted_workflow_runs

    assert asyncio.run(reconcile_interrupted_workflow_runs()) == 1
    notes, _ = asyncio.run(_count_notes())
    assert len(notes) == 1
    assert notes[0].kind == "workflow_attention"
    assert notes[0].source_id == "wf-sn-restart"
    assert notes[0].run_id == "wfr-sn-restart"

    # The run is now interrupted in the DB, and reconciliation is a
    # no-op for it: no duplicate notification.
    async def _run_status():
        from backend.database import AsyncSessionLocal
        from backend.models import WorkflowRun

        async with AsyncSessionLocal() as db:
            return (await db.get(WorkflowRun, "wfr-sn-restart")).status

    assert asyncio.run(_run_status()) == "interrupted"
    r = client.post("/api/notifications/reconcile", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["backfilled"] == 0
    notes, _ = asyncio.run(_count_notes())
    assert len(notes) == 1


# ---------------------------------------------------------------------------
# Backfill: a pre-batch automation run gets one attention notification
# ---------------------------------------------------------------------------

def test_backfill_pre_batch_automation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    # FIX29-B: chat automations require a message at create now;
    # this call predated that validation and never reached reconcile.
    auto_id = _make_automation(client, h, "chat", name="Old auto",
                               config={"message": "Hello"})

    async def _backdate():
        from backend.database import AsyncSessionLocal
        from backend.models import Automation

        async with AsyncSessionLocal() as db:
            auto = await db.get(Automation, auto_id)
            auto.last_run = datetime.now(UTC) - timedelta(hours=2)
            await db.commit()

    asyncio.run(_backdate())
    notes, _ = asyncio.run(_count_notes())
    assert notes == []

    r = client.post("/api/notifications/reconcile", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["backfilled"] == 1
    notes, _ = asyncio.run(_count_notes())
    assert len(notes) == 1
    assert notes[0].kind == "automation_attention"
    assert notes[0].source_id == auto_id
    assert "no notification was kept" in notes[0].body

    r = client.post("/api/notifications/reconcile", headers=h)
    assert r.json()["backfilled"] == 0
    notes, _ = asyncio.run(_count_notes())
    assert len(notes) == 1


# ---------------------------------------------------------------------------
# Owner scoping: another user's rows never leak into the inbox
# ---------------------------------------------------------------------------

def test_notifications_are_owner_scoped(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())

    async def _seed_other():
        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import Notification, User

        async with AsyncSessionLocal() as db:
            other = User(username="sn_other", password_salt="00",
                         password_hash=_hash_password("StrongPass123!", "00"))
            db.add(other)
            await db.flush()
            db.add(Notification(user_id=other.id, dedup_key="sn:other:1",
                                kind="automation_completed", title="Other",
                                source_type="automation", source_id="auto-y"))
            db.add(Notification(user_id=uid, dedup_key="sn:mine:1",
                                kind="automation_completed", title="Mine",
                                source_type="automation", source_id="auto-z"))
            await db.commit()
            return other.id

    other_id = asyncio.run(_seed_other())
    listed = client.get("/api/notifications", headers=h).json()["notifications"]
    assert [n["title"] for n in listed] == ["Mine"]

    notes, _ = asyncio.run(_count_notes())
    other_note = next(n for n in notes if n.user_id == other_id)
    r = client.post(f"/api/notifications/{other_note.id}/read", headers=h)
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Scheduler exception before any run row: slot-keyed failure notification
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_scheduler_exception_records_slot_notification(tmp_path, monkeypatch):
    """The loop's exception path (D-SN-9d): run_workflow_row raises
    before creating a run row, so the slot-keyed workflow_failed
    notification is recorded and the workflow's next_run still
    advances — a re-tick of the same slot dedups.

    The 30s tick is fast-forwarded by patching asyncio.sleep; the
    loop is cancelled in a finally block so it never outlives the test.
    """
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from httpx import ASGITransport, AsyncClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sn-scheduler.db")
    monkeypatch.setenv("SANGAM_WORKFLOW_SCHEDULER", "1")
    reset_engine_for_testing()

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()

    real_sleep = asyncio.sleep

    async def _fast_sleep(delay):
        await real_sleep(0.05)

    monkeypatch.setattr("asyncio.sleep", _fast_sleep)

    async def _boom_run(wf, db, run_input):
        raise RuntimeError("boom before run row")

    monkeypatch.setattr("backend.workflows.run_workflow_row", _boom_run)

    task = None
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.post("/api/auth/register",
                                  json={"username": "sn_sched", "password": "StrongPass123!"})
            assert r.status_code == 201, r.text
            csrf = client.cookies.get("sangam_csrf")
            if csrf:
                client.headers["X-CSRF-Token"] = csrf
            r = await client.post("/api/workflows", json={
                # Born-off (SAFE-0): the scheduler only runs workflows
                # the owner has switched on, so enable explicitly.
                "name": "Ticking", "trigger": "daily", "enabled": True,
                "definition": {"nodes": [{"id": "n1", "type": "text", "config": {"text": "hi"}}],
                               "edges": []},
            })
            assert r.status_code == 201, r.text
            wf_id = r.json()["id"]

            due_at = datetime.now(UTC) - timedelta(hours=1)

            async def _backdate():
                from backend.database import AsyncSessionLocal
                from backend.models import Workflow

                async with AsyncSessionLocal() as db:
                    wf = await db.get(Workflow, wf_id)
                    wf.next_run = due_at
                    await db.commit()

            await _backdate()

            from backend.workflows import start_workflow_scheduler

            task = asyncio.create_task(start_workflow_scheduler())

            deadline = time.monotonic() + 10.0
            found = None
            while time.monotonic() < deadline:
                notes, _ = await _count_notes()
                found = [n for n in notes if n.source_id == wf_id]
                if found:
                    break
                await real_sleep(0.1)
            assert found, "scheduler tick recorded no notification"
            assert len(found) == 1
            assert found[0].kind == "workflow_failed"
            assert found[0].dedup_key.startswith(f"workflow:{wf_id}:slot:")
            assert found[0].run_id is None
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
