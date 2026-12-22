"""P51 batch19 agent B: deeper customer journeys.

Probed documents (extract/compare/report/synthesize),
automation + workflow schedules, media/design/voice plain
states, telling settings and QR pairing states, end to end
on a fresh account. Defects fixed:

- Natural automation/workflow triggers were refused while
  "daily@07:00"/cron worked: "daily 7am", "every day at
  7 am", "every Monday at 9", "monthly 1st 9:00", "every
  2 hours", "har roz subah 7 baje" (and Devanagari twin).
  Impossible times/days, zero/oversized intervals and a
  time-less "every morning" still refuse — no invented time.
- A spaces-only workflow name saved (create and update) a
  workflow the person could not identify in their list;
  automations already refused this plainly. Padded names
  are trimmed.
- Voice TTS with blank text answered 503 (missing engine)
  instead of 422 (input to fix), unlike blank image prompt
  and empty summary. The no-engine state stays 503 plain.
- Media-job plain states were terse field names ("image
  needs prompt", "tts needs text", unknown kind with no
  list); now plain sentences, unknown kind lists the kinds.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_natural_triggers_schedule_plainly():
    from backend.automations import parse_schedule, validate_automation

    # 2026-12-20 is a Sunday.
    now = datetime(2026, 12, 20, 0, 0, tzinfo=UTC)
    cases = {
        "daily 7am": (20, 7), "daily 7:00 am": (20, 7),
        "daily 7pm": (20, 19), "daily 12pm": (20, 12),
        "every day at 7 am": (20, 7),
        "weekdays at 9am": (21, 9),
        "every weekend at 10am": (20, 10),
        "monday 9:00": (21, 9), "every Monday at 9": (21, 9),
        "mondays at 9am": (21, 9),
        "every morning at 7": (20, 7),
        "every evening at 7": (20, 19),
        "har roz subah 7 baje": (20, 7),
        "roz shaam 7:30 baje": (20, 19),
        "har somvaar subah 9 baje": (21, 9),
        "हर रोज़ सुबह 7 बजे": (20, 7),
    }
    for trigger, (day, hour) in cases.items():
        assert validate_automation(trigger, "chat") is None, trigger
        nxt = parse_schedule(trigger, now)
        assert (nxt.day, nxt.hour) == (day, hour), (trigger, nxt)
    assert parse_schedule("monthly 1st 9:00", now) == datetime(
        2027, 1, 1, 9, 0, tzinfo=UTC)
    # A month without the stated day is skipped, not clamped.
    assert parse_schedule(
        "monthly 31st 9:00",
        datetime(2027, 2, 1, tzinfo=UTC)) == datetime(
            2027, 3, 31, 9, 0, tzinfo=UTC)
    assert parse_schedule("every 2 hours", now) == datetime(
        2026, 12, 20, 2, 0, tzinfo=UTC)
    assert parse_schedule("every 30 minutes", now) == datetime(
        2026, 12, 20, 0, 30, tzinfo=UTC)
    # Wall-clock forms honour the zone; elapsed forms do not move.
    assert parse_schedule("daily 7am", now, "Asia/Kolkata") == \
        datetime(2026, 12, 20, 1, 30, tzinfo=UTC)
    assert parse_schedule("every 2 hours", now, "Asia/Kolkata") == \
        datetime(2026, 12, 20, 2, 0, tzinfo=UTC)
    for trigger in ("daily 13pm", "daily 25:00", "monday 25:00",
                    "monthly 32nd 9:00", "every 0 hours",
                    "every 200 hours", "every morning",
                    "daily whenever", "banana 9:00"):
        assert validate_automation(trigger, "chat") is not None, trigger
        assert parse_schedule(trigger, now) is None, trigger
    # Established forms unchanged.
    for trigger in ("hourly", "weekly", "daily", "daily@07:00",
                    "daily 07:00", "0 9 * * *"):
        assert validate_automation(trigger, "chat") is None, trigger


def test_customer_journey_deeper_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base, _register_models, get_engine,
        reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b19b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    client = TestClient(create_app(), raise_server_exceptions=False)
    created = client.post("/api/auth/register", json={
        "username": "journey19b", "password": "StrongPass123!"})
    assert created.status_code in (200, 201), created.text
    login = client.post("/api/auth/login", json={
        "username": "journey19b", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    client.cookies.clear()

    # Documents deeper: extract / compare / report / synthesize.
    extract = client.post(
        "/api/documents/extract-structured", headers=headers, json={
            "text": "Invoice dated 12 Aug 2026. Total: Rs 1,500.",
            "schema": {"fields": [{"name": "total", "type": "money"},
                                  {"name": "date", "type": "date"}]}})
    assert extract.status_code == 200, extract.text
    assert extract.json()["found"] == 2
    compare = client.post("/api/documents/compare", headers=headers,
                          json={"text_a": "the cat sat",
                                "text_b": "the dog sat"})
    assert compare.status_code == 200, compare.text
    report = client.post("/api/documents/report", headers=headers, json={
        "title": "  ",
        "documents": [{"text": "Revenue grew."}]})
    assert report.status_code == 422
    assert "needs a title" in report.text
    synth = client.post("/api/documents/synthesize", headers=headers,
                        json={"question": "revenue?", "texts": []})
    assert synth.status_code == 422
    assert "at least one" in synth.text

    # Automation: natural trigger saves disabled (never
    # auto-activated by this journey).
    auto = client.post("/api/automations", headers=headers, json={
        "name": "Morning note", "trigger": "har roz subah 7 baje",
        "action": "chat", "config": {"message": "drink water"},
        "enabled": False})
    assert auto.status_code == 201, auto.text
    listed = client.get("/api/automations", headers=headers)
    rows = listed.json()["automations"]
    assert len(rows) == 1 and rows[0]["enabled"] is False
    assert rows[0]["next_run"]

    # Workflow: blank name refused plainly, padded name trimmed,
    # natural schedule accepted, template journey still works.
    definition = {
        "nodes": [
            {"id": "greet", "type": "text",
             "config": {"template": "Hello {{input.name}}"},
             "x": 20, "y": 20},
            {"id": "shout", "type": "transform",
             "config": {"op": "upper"}, "x": 280, "y": 20}],
        "edges": [{"from": "greet", "to": "shout"}]}
    blank = client.post("/api/workflows", headers=headers, json={
        "name": "   ", "definition": definition, "enabled": False})
    assert blank.status_code == 422, blank.text
    assert "Enter a workflow name" in blank.text
    wf = client.post("/api/workflows", headers=headers, json={
        "name": "  Greet flow  ", "definition": definition,
        "trigger": "every Monday at 9", "enabled": False})
    assert wf.status_code == 201, wf.text
    assert wf.json()["name"] == "Greet flow"
    assert wf.json()["next_run"]
    wid = wf.json()["id"]
    renamed = client.put(f"/api/workflows/{wid}", headers=headers,
                         json={"name": "  ", "definition": definition,
                               "enabled": False})
    assert renamed.status_code == 422
    assert "Enter a workflow name" in renamed.text
    run = client.post(f"/api/workflows/{wid}/run", headers=headers,
                      json={"input": {"name": "Abhi"}})
    assert run.status_code == 202, run.text

    # Media/design plain states.
    unknown = client.post("/api/media-jobs", headers=headers,
                          json={"kind": "hologram", "prompt": "a diya"})
    assert unknown.status_code == 422
    assert "Use one of:" in unknown.text and "video" in unknown.text
    image_blank = client.post("/api/media-jobs", headers=headers,
                              json={"kind": "image", "prompt": "  "})
    assert image_blank.status_code == 422
    assert "describing what to generate" in image_blank.text
    tts_blank_job = client.post("/api/media-jobs", headers=headers,
                                json={"kind": "tts", "text": "  "})
    assert tts_blank_job.status_code == 422
    assert "Write the words to speak first" in tts_blank_job.text
    poster = client.post("/api/posters/export-svg", headers=headers,
                         json={"design": {
                             "version": 1, "width": 800, "height": 600,
                             "layers": [{
                                 "id": "t1", "type": "text",
                                 "name": "Title", "text": "Diwali Sale",
                                 "x": 10, "y": 10, "width": 300,
                                 "height": 60, "font_size": 32,
                                 "color": "#111111"}]}})
    assert poster.status_code == 200, poster.text
    assert "Diwali Sale" in poster.text
    bad_colour = client.post("/api/posters/export-svg", headers=headers,
                             json={"design": {
                                 "version": 1, "width": 800,
                                 "height": 600, "background": "banana",
                                 "layers": []}})
    assert bad_colour.status_code == 422
    assert "hex colour" in bad_colour.text

    # Voice: blank text is input to fix (422) before any engine
    # state; real text on a no-engine Sangam stays plain 503.
    voice_blank = client.post("/api/voice/tts", headers=headers,
                              json={"text": "  "})
    assert voice_blank.status_code == 422, voice_blank.text
    assert "Nothing to speak" in voice_blank.text
    voice = client.post("/api/voice/tts", headers=headers,
                        json={"text": "Namaste"})
    if voice.status_code == 503:  # no engine in this VM
        assert "not set up" in voice.text
        for jargon in ("PATH", "API_KEY", "pip install"):
            assert jargon not in voice.text

    # Telling: plain settings states, invalid values refused
    # without clobbering the saved settings.
    telling = client.get("/api/telling", headers=headers)
    assert telling.status_code == 200, telling.text
    bad_quiet = client.put("/api/telling/settings", headers=headers,
                           json={"settings": {"quiet_start": "25:00"}})
    assert bad_quiet.status_code == 422
    assert "quiet_start must be a time" in bad_quiet.text
    good = client.put("/api/telling/settings", headers=headers, json={
        "settings": {"timezone": "Asia/Kolkata",
                     "quiet_start": "22:30", "quiet_end": "6:30"}})
    assert good.status_code == 200, good.text
    assert good.json()["settings"]["quiet_end"] == "06:30"

    # QR pairing plain states: LAN off is said plainly with the
    # place to turn it on; a bad code stays one generic answer.
    pairing = client.post("/api/devices/pairing/start",
                          headers=headers, json={})
    if pairing.status_code == 403:  # LAN off by default
        assert "LAN mode is off" in pairing.text
        assert "Settings" in pairing.text
    bad_code = client.post("/api/devices/pairing/request", json={
        "code": "000000", "device_name": "phone"})
    assert bad_code.status_code == 404
    assert "pairing code is not right or has expired" in bad_code.text
    missing = client.get("/api/devices/pairing/nope123",
                         headers=headers)
    assert missing.status_code == 404
    assert "Start a fresh pairing code" in missing.text
