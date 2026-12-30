"""Round P lane C (design/media/automation/notifications).

Defects reproduced in real Chromium (desktop + 390px, isolated
backend, mock provider, no media engines) at base a605a4766:

1. An automation set for 09:00 Asia/Kolkata (next run correctly
   03:30 UTC) was labelled "Every day at 09:00 UTC" on its card:
   the light list dropped config.timezone and the card assumed
   UTC. The list now carries the timezone slice and the card
   says India time (IST) / the real zone / world time (UTC).
2. Run-while-off reasons lived only in hover titles (invisible
   on a phone) on the automation card and workflow list row;
   both now say it on the card/row. Canvas already did.
3. Media history search showed raw status codes ("failed",
   "succeeded") and job announcements said "succeeded" /
   "awaiting approval"; plain words now, like the gallery chips.
4. A saved design system came back after reload inside the
   closed guide section — download row and status invisible.
   The section now opens when a saved system exists; the brief
   draft already survived reload.
5. Notifications for a background chat reply, calendar/life
   reminder, backup or agent task had no Open button (only
   workflow/automation did), and Open left a dead Back entry.

Verified working, no change: template workflow born off with
canvas Run disabled + visible reason, India-time canvas option,
scheduled-runs switch copy, media no-engine plain failure,
theme/accent/colour-vision (deuteranopia + leaf accent in dark)
applying and surviving reload, 390px no overflow.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FE = ROOT / "mainfiles" / "frontend" / "js"


def _read(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


def _client(tmp_path, monkeypatch):
    async def _create_all():
        import backend.models  # noqa: F401 — register tables
        from backend.config import settings
        from backend.database import (
            Base,
            get_engine,
            reset_engine_for_testing,
        )

        monkeypatch.setattr(
            settings, "DATABASE_URL",
            f"sqlite+aiosqlite:///{tmp_path}/rp-c-test.db")
        reset_engine_for_testing()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    from backend.main import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    r = client.post("/api/auth/register", json={
        "username": "rp_c_user", "password": "StrongPass123!"})
    data = r.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    return client, headers


def test_automation_list_carries_timezone_for_the_card(
        tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    r = client.post("/api/automations", headers=h, json={
        "name": "India morning note", "trigger": "daily@09:00",
        "action": "chat", "enabled": False,
        "config": {"message": "Namaste",
                   "timezone": "Asia/Kolkata"}})
    assert r.status_code in (200, 201), r.text
    rows = client.get("/api/automations", headers=h).json()["automations"]
    assert len(rows) == 1
    # Born off, and the stored next run is 09:00 IST = 03:30 UTC.
    assert rows[0]["enabled"] is False
    assert rows[0]["config"]["timezone"] == "Asia/Kolkata"
    assert rows[0]["next_run"].endswith("T03:30:00")
    # The rest of the config still stays off the light list.
    assert "message" not in rows[0]["config"]


def test_automation_card_says_real_timezone_and_off_reason():
    auto = _read("features/automations/ui.js")
    assert "India time (IST)" in auto
    assert "world time (UTC)" in auto
    assert "scheduleLabel(a.trigger, a.config?.timezone)" in auto
    assert "at ${day[2]} UTC" not in auto
    assert ("Switched off — switch it on first, then Run now works."
            in auto)
    # Check-first badge in plain words, not the raw kind code.
    assert "check first:" in auto
    assert "check: ${escapeHtml(a.config.check.kind)}" not in auto


def test_workflow_row_says_off_reason_without_hover():
    wf = _read("features/workflows/workflows.js")
    assert ("Switched off — switch it on first, then Run works. "
            in wf)
    assert "row.dataset.enabled === '1'" in wf


def test_media_search_and_announcements_plain_status():
    media = _read("features/media/media.js")
    assert "statusLabel(j.status)" in media
    assert "${escapeHtml(i.status)}" not in media
    assert "finished.`" in media
    assert "is waiting for your approval" in media
    assert "awaiting approval" not in media
    assert "succeeded.`" not in media


def test_saved_design_system_visible_after_reload():
    design = _read("features/design/design-studio.js")
    assert "bodyEl.querySelector('#dsGuide').open = true;" in design
    assert "Your saved design system is ready" in design


def test_notification_open_reaches_every_recorded_kind():
    notes = _read("features/notifications/notifications.js")
    for target in ("'Open workflow'", "'Open automation'",
                   "'Open calendar'", "'Open backups'",
                   "'Open activity'", "'Open chat'"):
        assert target in notes, target
    assert "openChat(openChatId)" in notes
    # Open must not leave a dead Back entry behind the panel.
    assert "popOverlayHistory(closePanelForBack)" in notes
