"""FIX8-CUSTOMER pins: customer-journey defects found end-to-end.

Evidence: tests/e2e/probe_fix8_customer.py (real server + Chromium,
fresh no-model account filled with customer work, every requirement
family + white/black-box) and docs/planning/fix8/FIX8-CUSTOMER.md.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/customer8.db")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    r = client.post("/api/auth/register",
                    json={"username": "customer8",
                          "password": "Demo-Password-123"})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


def test_register_models_complete_in_fresh_process():
    """_register_models() alone must cover every table.

    FIX8-CUSTOMER: it missed agent_approvals + the 5 security_* tables
    (182 of 188), so any entry point calling init_db without importing
    backend.main first (scripts, test harnesses) created a database
    where provider-key save, backup and approvals failed with
    "no such table: security_audit". Checked in a fresh subprocess
    because in-suite imports pollute Base.metadata and hide the gap.
    """
    code = (
        "import sys; sys.path.insert(0, 'mainfiles')\n"
        "from backend.database import Base, _register_models\n"
        "_register_models()\n"
        "print(len(Base.metadata.tables))\n"
        "print(sorted(t for t in Base.metadata.tables\n"
        "             if t.startswith('security_') or t == 'agent_approvals'))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], check=False, cwd=ROOT,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.strip().splitlines()
    assert int(lines[0]) >= 188, lines
    for table in ("agent_approvals", "security_audit", "security_runs",
                  "security_findings", "security_allowlist_targets",
                  "security_catalog_settings"):
        assert table in lines[1], lines


def test_calendar_own_export_reimport_dedupes(tmp_path, monkeypatch):
    """Re-importing Sangam's own .ics export must not duplicate events.

    The export writes UID sangam-{event_id}@sangam for manual events,
    which carry no external_uid; the import dedupe only matched
    external_uid, so a customer restoring their own export doubled
    every event (probe journey C15).
    """
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    now = dt.datetime.now(dt.UTC)
    r = client.post("/api/calendar/events", headers=h, json={
        "title": "Weekly class", "timezone": "Asia/Kolkata",
        "starts_at": (now + dt.timedelta(days=1)).isoformat(),
        "ends_at": (now + dt.timedelta(days=1, hours=1)).isoformat(),
        "recurrence": {"freq": "weekly", "count": 4},
        "reminder_minutes": [30], "color": "#8a4b12"})
    assert r.status_code == 201, r.text
    ics = client.get("/api/calendar/export.ics", headers=h)
    assert ics.status_code == 200, ics.text
    imp = client.post("/api/calendar/import", headers=h,
                      json={"ics_text": ics.text})
    assert imp.status_code == 200, imp.text
    assert imp.json()["imported"] == 0, imp.text
    assert imp.json()["updated"] == 1, imp.text
    found = client.get("/api/calendar/events?q=Weekly", headers=h)
    assert found.json()["total"] == 1, found.text
    # Colour (not carried by iCal) and reminders survive the round-trip.
    ev = client.get(f"/api/calendar/events/{r.json()['id']}", headers=h)
    assert ev.json()["color"] == "#8a4b12", ev.text
    assert ev.json()["reminder_minutes"] == [30], ev.text


def test_customer_probe_exists_with_journeys():
    # Suite X stale-pin fix: probe_fix8_customer.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix8_customer.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
