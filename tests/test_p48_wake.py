"""P48-WAKE: wake-word honesty + instant no-model commands + egress.

Pins: (1) no wake-word engine is bundled or faked — the setting
is disabled with the reason, push-to-talk is the path; (2) the
instant router parses strictly, runs owner-scoped with no model
(open/time/date/what-needs-me/note/reminder/calculate/spoken
replies/stop/undo/wake/OS-honesty), and declines everything else
to the normal chat pipeline; (3) the egress table is built from
live configuration (local vs remote voice server, Ollama and
gateway endpoints) and never shows a key; (4) spoken-by-default
is the existing voiceAutoSpeak setting, plainly labelled;
(5) frontend wiring (candidate check before the model check,
undo handles, egress render). No engine, no key, no network.
"""
from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.instant_commands import parse_instant_command  # noqa: E402

# --- strict grammar -----------------------------------------------------

@pytest.mark.parametrize("text,command", [
    ("open image tab", "open_surface"),
    ("Sangam, open the workflows", "open_surface"),
    ("what time is it?", "time"),
    ("what's today's date", "date"),
    ("what needs me", "what_needs_me"),
    ("note: buy milk", "note"),
    ("make a note saying call home", "note"),
    ("remind me to call home in 2 hours", "reminder"),
    ("remind me to pay rent tomorrow at 9 am", "reminder"),
    ("calculate 12 * 30", "calculate"),
    ("what is 12+30", "calculate"),
    ("speak replies aloud", "spoken_replies"),
    ("stop speaking replies", "spoken_replies"),
    ("stop", "stop"),
    ("undo that", "undo"),
    ("turn on wake word", "wake_word"),
    ("hey Sangam", "wake_word"),
    ("turn the volume up", "os_unavailable"),
    ("lock the computer", "os_unavailable"),
    ("instant help", "help"),
])
def test_instant_grammar_matches(text, command):
    plan = parse_instant_command(text)
    assert plan is not None and plan["command"] == command, text


@pytest.mark.parametrize("text", [
    "write a poem about time",
    "what is the capital of France",
    "open image tab and create a cat",   # compound: model path
    "note",                              # nothing to save
    "remind me",                         # nothing to remind
    "delete my notes",
    "stop the automation please and tell me why",
    "what needs me tomorrow after the meeting about budgets",
    "",
    "x" * 501,
])
def test_instant_grammar_declines_to_model(text):
    assert parse_instant_command(text) is None, text


def test_reminder_time_parsing_is_exact():
    plan = parse_instant_command("remind me to call home in 2 hours")
    assert plan["title"] == "call home"
    assert plan["due"] == {"kind": "in_minutes", "minutes": 120}
    plan = parse_instant_command("remind me to pay rent tomorrow at 9 am")
    assert plan["title"] == "pay rent"
    assert plan["due"] == {"kind": "day_at", "day": "tomorrow",
                           "hour": 9, "minute": 0}
    plan = parse_instant_command("remind me to stretch at 5:30 pm")
    assert plan["due"] == {"kind": "next_at", "hour": 17, "minute": 30}
    # No time: none invented, title keeps the user's words.
    plan = parse_instant_command("remind me to water the plants")
    assert plan["due"] == {"kind": "none"}
    assert plan["title"] == "water the plants"


# --- API ------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    import asyncio

    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/p48.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p48_wake_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _instant(client, headers, text):
    resp = client.post("/api/voice/instant-command",
                       headers=headers, json={"text": text})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_instant_commands_end_to_end_no_model(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    body = _instant(client, headers, "what time is it?")
    assert body["handled"] is True and body["model_used"] is False
    assert "on this computer" in body["message"]

    body = _instant(client, headers, "calculate 12 * 30")
    assert body["message"] == "12 * 30 = 360."

    body = _instant(client, headers, "open image tab")
    assert body["visible_action"]["surface_id"] == "create.image"

    body = _instant(client, headers, "note: buy milk")
    assert body["handled"] is True
    note_id = body["undo_action"]["id"]
    notes = client.get("/api/quick-notes", headers=headers).json()
    rows = notes if isinstance(notes, list) else notes.get("notes", [])
    assert any(n["id"] == note_id for n in rows)
    # Undo handle is real: deleting through the owner route works.
    resp = client.delete(f"/api/quick-notes/{note_id}", headers=headers)
    assert resp.status_code == 200

    before = datetime.now(UTC).replace(tzinfo=None)
    body = _instant(client, headers,
                    "remind me to call home in 2 hours")
    assert body["handled"] is True
    due = datetime.fromisoformat(
        body["reminder"]["due_at"].replace("Z", ""))
    assert before + timedelta(minutes=115) < due \
        < before + timedelta(minutes=125)
    resp = client.delete(
        f"/api/life/entries/{body['undo_action']['id']}",
        headers=headers)
    assert resp.status_code == 200

    body = _instant(client, headers, "what needs me")
    assert body["handled"] is True and body["message"]

    body = _instant(client, headers, "speak replies aloud")
    assert body["visible_action"] == {
        "kind": "setting_changed", "key": "voiceAutoSpeak",
        "value": True}

    # Honest refusals, nothing faked.
    body = _instant(client, headers, "turn on wake word")
    assert "not available yet" in body["message"]
    assert "push-to-talk" in body["message"]
    body = _instant(client, headers, "undo")
    assert "nothing" in body["message"].lower()
    body = _instant(client, headers, "turn the volume up")
    assert "cannot do that instantly" in body["message"]

    # Not a command: declines, caller sends normally.
    body = _instant(client, headers, "write a poem about time")
    assert body == {"handled": False, "model_used": False}


def test_instant_command_requires_auth(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    resp = client.post("/api/voice/instant-command",
                       json={"text": "what time is it"})
    assert resp.status_code in (401, 403)


def test_egress_table_truthful_and_keyless(tmp_path, monkeypatch):
    from backend.config import settings

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    monkeypatch.setattr(settings, "VOICE_OPENAI_BASE_URL",
                        "https://voice.example.com")
    monkeypatch.setattr(settings, "VOICE_OPENAI_API_KEY",
                        "sk-test-never-shown")
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL",
                        "http://localhost:11434")

    resp = client.get("/api/voice/egress", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "sk-test-never-shown" not in resp.text
    rows = {row["mode"]: row for row in body["rows"]}
    assert rows["Instant commands (no model)"]["leaves"] == "stays"
    assert rows["Chat with a local model (Ollama)"]["leaves"] == "stays"
    assert rows["Chat with a cloud provider"]["leaves"] == "leaves"
    voice_server = rows["Voice server (OpenAI-compatible)"]
    assert voice_server["leaves"] == "leaves"
    assert "voice.example.com" in voice_server["current"]
    assert rows["Browser voice typing"]["leaves"] == "conditional"
    assert rows["Wake word"]["leaves"] == "stays"
    assert "not always listening" in rows["Wake word"]["what"]

    # A local voice server flips the row honestly.
    monkeypatch.setattr(settings, "VOICE_OPENAI_BASE_URL",
                        "http://127.0.0.1:9000")
    body = client.get("/api/voice/egress", headers=headers).json()
    rows = {row["mode"]: row for row in body["rows"]}
    assert rows["Voice server (OpenAI-compatible)"]["leaves"] == "local"

    # A non-local Ollama address flips its row too.
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL",
                        "https://ollama.example.com")
    body = client.get("/api/voice/egress", headers=headers).json()
    rows = {row["mode"]: row for row in body["rows"]}
    assert rows["Chat with a local model (Ollama)"]["leaves"] == "leaves"


def test_manifest_carries_wake_push_to_talk_egress(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    body = client.get("/api/voice/manifest", headers=headers).json()
    caps = body["capabilities"]
    assert caps["wake_word"]["available"] is False
    assert caps["push_to_talk"] is True
    assert caps["instant_commands"] is True
    assert caps["spoken_replies_by_default_setting"] == "voiceAutoSpeak"
    assert caps["live_speech_to_speech"] is False  # SG-0676 Partial
    assert body["egress"]["rows"]


# --- no wake engine in tree ------------------------------------------------

def test_no_wake_engine_dependency_or_model():
    requirements = (_ROOT / "requirements.txt").read_text(
        encoding="utf-8").lower()
    for name in ("openwakeword", "pvporcupine", "porcupine",
                 "sherpa-onnx", "sherpa_onnx", "vosk",
                 "pyaudio", "sounddevice"):
        assert name not in requirements, name
    backend = _ROOT / "mainfiles" / "backend"
    for path in backend.rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for name in ("import openwakeword", "import pvporcupine",
                     "import vosk"):
            assert name not in text, f"{path}: {name}"
        # P49-WAKE seam: sherpa_onnx may appear ONLY as the lazy
        # optional-engine import inside voice/wake.py's factory —
        # never top-level, never bundled, never in requirements
        # (asserted above). Any other file importing it fails.
        if "import sherpa_onnx" in text:
            assert path.name == "wake.py", path
            for line in text.splitlines():
                if "import sherpa_onnx" in line:
                    assert line.startswith("    "), line


# --- frontend wiring pins ---------------------------------------------------

def _read(rel):
    return (_ROOT / "mainfiles" / "frontend" / rel).read_text(
        encoding="utf-8")


def test_frontend_instant_and_settings_wiring():
    chat = _read("js/features/chat/chat.js")
    instant = _read("js/features/chat/instant_commands.js")
    voice = _read("js/features/voice/voice.js")
    # Instant pre-routing runs before the no-model refusal, so the
    # floor works with nothing connected.
    assert chat.index("isInstantCandidate") < chat.index(
        "Connect a model first")
    assert "Instant command, " in chat and "no model used" in chat
    assert "/voice/instant-command" in instant
    assert "instant_note" in instant and "instant_reminder" in instant
    assert "apiDelete" in instant
    # Wake-word setting: present, disabled, honest.
    assert "data-voice-wakeword disabled" in voice
    assert "Not available yet" in voice
    assert "not always listening" in voice
    assert "push-to-talk" in _read("js/features/voice/controller.js")
    # Spoken by default: plain label over the existing setting.
    assert "Speak replies aloud by default" in voice
    assert "data-voice-autospeak" in voice
    # Egress table rendered from the live endpoint, not hardcoded.
    assert "/voice/egress" in voice
    assert "What leaves this computer" in voice
    assert "voice-egress-row" in voice
