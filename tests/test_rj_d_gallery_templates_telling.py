"""Round J lane D (image/design gallery + automation templates +
notifications/telling journeys).

Defects reproduced in real Chromium (desktop + 390px, Asia/Kolkata,
no model/engine) at base e967eb9e7:

1. The telling strip never showed on open: refresh(collect)
   treated the apiPost Response as the digest JSON, so
   needs_you/info were undefined and the strip hid itself until
   the 60-second poll. Finished-work updates sat unseen.
2. Switching on a manual workflow said "It will run on its
   trigger" — a Daily reminder / Morning brief template switched
   on that way never runs by itself, and nothing said to change
   Starts on the canvas. The daily 9:00 start is world time
   (UTC) but was labelled as plain 9:00.
3. A manual workflow run's notification (and telling) claimed
   "The scheduled workflow run completed successfully."
4. Template cards and Monday routine cards spoke developer:
   "two-node starter: template, then transform", "approval
   value", "node group instantiated", "subgraph", "0 event(s)",
   a note naming GET /insights/weekly-recap, and "Monday
   morning" for a 09:00 UTC routine.
5. The image gallery had attach/download but no remove, so a
   wrong or private image stayed listed forever; its detail
   offered Re-run for edited photos with no saved prompt, which
   always failed. Design's empty preview pointed at an example
   "on the left" (above, on a phone), and a title-less
   notification would show its raw kind code.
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
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    async def _create_all():
        monkeypatch.setattr(
            settings, "DATABASE_URL",
            f"sqlite+aiosqlite:///{tmp_path}/rj-d-test.db")
        reset_engine_for_testing()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    r = client.post("/api/auth/register", json={
        "username": "rj_d_user", "password": "StrongPass123!"})
    data = r.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    return client, headers


def test_template_cards_plain_and_start_paused(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    templates = client.get("/api/workflows/templates", headers=h).json()
    rows = templates["templates"]
    assert len(rows) == 16
    jargon = ("two-node", "approval value", "instantiated",
              "subgraph", "event(s)", "file(s)", "rescue path",
              "Condition node")
    for row in rows:
        for word in jargon:
            assert word not in row["name"], row
            assert word not in row["description"], row
    morning = next(r for r in rows if r["id"] == "morning-brief-no-ai")
    tell = next(n for n in morning["definition"]["nodes"]
                if n["id"] == "tell")
    assert "Calendar events today:" in tell["config"]["message"]
    # Using a template never auto-activates: paused, manual start.
    created = client.post(
        "/api/workflows/templates/morning-brief-no-ai/instantiate",
        headers=h, json={})
    assert created.status_code in (200, 201), created.text
    wf = created.json()
    assert wf["enabled"] is False
    assert wf["trigger"] == "manual"


def test_manual_run_notification_not_called_scheduled(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    wf = client.post(
        "/api/workflows/templates/morning-brief-no-ai/instantiate",
        headers=h, json={}).json()
    detail = client.get(f"/api/workflows/{wf['id']}", headers=h).json()
    on = client.put(f"/api/workflows/{wf['id']}", headers=h, json={
        "name": detail["name"], "definition": detail["definition"],
        "trigger": detail["trigger"], "enabled": True})
    assert on.status_code == 200, on.text
    run = client.post(f"/api/workflows/{wf['id']}/run",
                      headers=h, json={"input": {}})
    assert run.status_code in (200, 201, 202), run.text
    notes = client.get("/api/notifications", headers=h).json()
    bodies = [n["body"] for n in notes["notifications"]]
    assert bodies, "manual run should notify"
    assert not any("scheduled" in body for body in bodies), bodies
    assert any("Calendar events today: 0" in body for body in bodies)
    # The digest holds info during quiet hours. Exercise immediate
    # delivery regardless of the runner's clock, using this account only.
    prefs = client.put("/api/telling/settings", headers=h, json={
        "settings": {"quiet_start": None, "quiet_end": None}})
    assert prefs.status_code == 200, prefs.text
    # The next-open telling digest carries the finished update;
    # the strip must parse the collect response as JSON to show it.
    collect = client.post("/api/telling/collect", headers=h, json={})
    assert collect.status_code == 200, collect.text
    assert collect.json()["info"], collect.text
    strip = _read("features/telling/strip.js")
    assert "await (await apiPost('/telling/collect', {})).json()" in strip
    assert "data = await apiPost('/telling/collect'" not in strip
    assert "these updates" in strip  # plural View label


def test_routine_templates_plain_and_disabled(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    rows = client.get("/api/routine-templates", headers=h).json()
    assert len(rows) == 2
    for row in rows:
        assert "GET /" not in row["note"]
        assert "connector declares" not in row["note"]
        assert "Monday morning" not in row["description"]
        assert "Monday-morning" not in row["description"]
    created = client.post(
        f"/api/routine-templates/{rows[0]['slug']}/instantiate",
        headers=h, json={})
    assert created.status_code in (200, 201), created.text
    assert created.json()["enabled"] is False
    again = client.post(
        f"/api/routine-templates/{rows[0]['slug']}/instantiate",
        headers=h, json={}).json()
    assert again["created"] is False
    assert again["enabled"] is False


def test_workflow_switch_on_and_start_labels_honest():
    js = _read("features/workflows/workflows.js")
    assert "It runs only when you press Run" in js
    assert "change Starts" in js
    assert "will run on its trigger" not in js
    assert "Every day at 9:00 world time (UTC)" in js
    assert "world time (UTC)" in js
    assert "· reusable steps" in js
    assert "· subgraph" not in js


def test_image_gallery_remove_undo_and_rerun_honesty():
    js = _read("features/image/image.js")
    assert 'data-act="remove"' in js
    assert "Remove from gallery" in js
    assert "Only this gallery card goes" in js
    assert "action: { label: 'Undo'" in js
    assert "restoreGalleryEntry" in js
    # Re-run is off, with the reason, when no prompt was saved.
    assert "canRerun" in js
    assert "No saved prompt, so Re-run is off" in js


def test_design_and_notification_plain_labels():
    design = _read("features/design/design-studio.js")
    assert "example on the left" not in design
    assert "pick an example brief above" in design
    notes = _read("features/notifications/notifications.js")
    assert "note.title || note.kind" not in notes
    hub = _read("features/agents/hub.js")
    assert "09:00 UTC automation" not in hub
    assert "9:00 world time (UTC)" in hub
