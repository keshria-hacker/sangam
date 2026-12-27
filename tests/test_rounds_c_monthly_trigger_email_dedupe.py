"""Round S lane C — automation/calendar/life/email journeys.

Real-Chromium journeys (desktop 1280 + phone 390, Asia/Kolkata)
plus API probes found, each reproduced before fixing:

1. A monthly cron trigger ("0 9 15 * *", salary day) was
   refused for most of the month — "Cron expression never
   fires in the next 8 days" — because the next-fire search
   stopped 8 days out. Yearly and 29-February triggers were
   refused almost always, and a monthly trigger created inside
   the 8-day window had its next fire set to None after firing:
   switched on, silently dead. The search now jumps
   month/day/hour up to 4 years (automations already did), an
   impossible date refuses in plain words, and the scheduler
   tick heals a switched-on trigger stranded with no next
   fire (recompute from now, no surprise catch-up; switched-off
   triggers untouched). A trigger with a blank name could also
   be saved through the API/agent path, leaving a blank card.
2. An email draft with the same person twice in To, or in
   both To and Cc, kept every copy, so one confirmed send
   delivered two copies. Recipients now dedupe
   (capitalisation-insensitive) at save and again at
   send-build for drafts saved earlier. Sending still always
   asks first; nothing auto-sends.

Sweep invariants re-checked and already true: calendar
end-after-start/empty-title/reminder/recurrence refusals in
plain words, .ics import twice updates not duplicates, life
import skips duplicates, habit/goal empty titles refused,
workflow duplicate/cycle/ghost steps refused plainly,
templates/automations/triggers born off.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="rsc.db"):
    import backend.calendar_events  # noqa: F401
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
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="rsc_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_next_cron_fire_monthly_yearly_and_leap_day():
    from backend.run_guardrails import next_cron_fire

    after = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)
    # Monthly, 19 days out — refused before Round S-C.
    assert next_cron_fire("0 9 15 * *", after, "Asia/Kolkata") == \
        datetime(2027, 1, 15, 3, 30, tzinfo=UTC)
    # Yearly and leap day, far beyond any 8-day window.
    assert next_cron_fire("0 9 1 6 *", after) == \
        datetime(2027, 6, 1, 9, 0, tzinfo=UTC)
    assert next_cron_fire("0 9 29 2 *", after) == \
        datetime(2028, 2, 29, 9, 0, tzinfo=UTC)
    # After a monthly fire the next slot is next month, not None
    # (the silently-dead switched-on trigger).
    fired = datetime(2027, 1, 15, 3, 30, tzinfo=UTC)
    assert next_cron_fire("0 9 15 * *", fired, "Asia/Kolkata") == \
        datetime(2027, 2, 15, 3, 30, tzinfo=UTC)
    # Truly impossible and malformed still return None.
    assert next_cron_fire("0 9 30 2 *", after) is None
    assert next_cron_fire("99 99 * * *", after) is None
    assert next_cron_fire("garbage", after) is None
    # Daily/weekly behaviour unchanged.
    assert next_cron_fire("0 9 * * *", after, "Asia/Kolkata") == \
        datetime(2026, 12, 27, 3, 30, tzinfo=UTC)


def test_monthly_trigger_created_born_off_with_ist_next_fire(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    made = client.post("/api/run-triggers", headers=h, json={
        "name": "Salary day", "kind": "cron",
        "cron_expr": "0 9 15 * *", "target_kind": "agent_task",
        "config": {"task": "Check salary",
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["enabled"] is False  # born off, never auto-activates
    nxt = datetime.fromisoformat(body["next_fire_at"])
    if nxt.tzinfo is None:
        nxt = nxt.replace(tzinfo=UTC)
    local = nxt.astimezone(ZoneInfo("Asia/Kolkata"))
    assert (local.day, local.strftime("%H:%M")) == (15, "09:00")

    # An impossible date refuses in plain words, no jargon.
    bad = client.post("/api/run-triggers", headers=h, json={
        "name": "Never", "kind": "cron", "cron_expr": "0 9 30 2 *",
        "target_kind": "agent_task", "config": {"task": "x"}})
    assert bad.status_code == 422, bad.text
    assert "can never happen" in bad.text
    assert "8 days" not in bad.text

    # A blank name cannot leave a blank card (API/agent path).
    blank = client.post("/api/run-triggers", headers=h, json={
        "name": "   ", "kind": "cron", "cron_expr": "0 9 * * *",
        "target_kind": "agent_task", "config": {"task": "x"}})
    assert blank.status_code == 422, blank.text
    assert "Give the trigger a name" in blank.text


def test_scheduler_heals_stranded_enabled_trigger_only(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    made = client.post("/api/run-triggers", headers=h, json={
        "name": "Monthly", "kind": "cron",
        "cron_expr": "0 9 15 * *", "target_kind": "agent_task",
        "config": {"task": "x", "timezone": "Asia/Kolkata"},
        "enabled": True})
    assert made.status_code == 201, made.text
    trigger_id = made.json()["id"]
    off = client.post("/api/run-triggers", headers=h, json={
        "name": "Monthly off", "kind": "cron",
        "cron_expr": "0 9 15 * *", "target_kind": "agent_task",
        "config": {"task": "x", "timezone": "Asia/Kolkata"}})
    assert off.status_code == 201, off.text

    async def _strand_and_tick():
        from sqlalchemy import select, update

        from backend.database import AsyncSessionLocal
        from backend.run_guardrail_models import RunTrigger
        from backend.run_guardrails import fire_due_triggers

        factory = AsyncSessionLocal
        async with factory() as db:
            # Simulate the pre-fix dead state on both rows.
            await db.execute(update(RunTrigger).values(
                next_fire_at=None))
            await db.commit()
        async with factory() as db:
            results = await fire_due_triggers(
                db, datetime(2026, 12, 27, 0, 0, tzinfo=UTC))
            rows = {r.id: r for r in (await db.execute(
                select(RunTrigger))).scalars()}
            return results, rows

    results, rows = asyncio.run(_strand_and_tick())
    # Healed to the next 15th 9am IST; nothing fired as catch-up.
    healed = rows[trigger_id].next_fire_at
    assert healed is not None
    if healed.tzinfo is None:
        healed = healed.replace(tzinfo=UTC)
    assert healed == datetime(2027, 1, 15, 3, 30, tzinfo=UTC)
    assert results == []
    # The switched-off trigger was not touched.
    assert rows[off.json()["id"]].next_fire_at is None
    assert rows[off.json()["id"]].enabled is False


def test_email_recipients_dedupe_and_never_auto_send(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com", "Friend@example.com",
               "other@example.com"],
        "cc": ["friend@example.com", "third@example.com"],
        "subject": "Hello", "body": "Body"})
    assert draft.status_code == 201, draft.text
    body = draft.json()
    assert body["to"] == ["friend@example.com",
                          "other@example.com"]
    assert body["cc"] == ["third@example.com"]
    assert body["status"] == "draft"  # never auto-sent

    # Editing keeps the same rule.
    edited = client.put(f"/api/email/drafts/{body['id']}",
                        headers=h, json={
                            "to": ["a@example.com"],
                            "cc": ["A@example.com"],
                            "subject": "Hello", "body": "Body"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["cc"] == []

    # Send still needs the explicit confirm first.
    refused = client.post(f"/api/email/drafts/{body['id']}/send",
                          headers=h, json={})
    assert refused.status_code == 422, refused.text


def test_build_mime_dedupes_legacy_draft_recipients():
    from types import SimpleNamespace

    from backend.email_inbox import build_mime

    acct = SimpleNamespace(from_name="", email_address="me@example.com")
    draft = SimpleNamespace(
        to_json='["friend@example.com", "Friend@example.com"]',
        cc_json='["friend@example.com", "third@example.com"]',
        subject="Hi", in_reply_to=None, references=None,
        body="Body", attachments_json="[]")
    mime = build_mime(acct, draft)
    assert mime["To"] == "friend@example.com"
    assert mime["Cc"] == "third@example.com"
