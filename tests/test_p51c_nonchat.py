"""P51-C: non-chat features working perfect + voice-note dictation.

Customer journeys with no model and no engine (the weak-laptop floor):
documents/office, automation + workflow builder, image/audio/video/
design plain states, voice/telling/undo/night, mobile QR pairing.
Defects fixed here: Hindi/Hinglish dictation had no English path
(now the speech engine's own translate task, never invented), the
no-engine voice message was jargon, document generate refused
md/txt/html, and a Hindi document title downloaded as "-------2026".
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from urllib.parse import unquote

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

# P51B124-F: real-shaped webm (EBML header + Segment) — a heard
# recording is container-checked before the engine, so fake
# bytes no longer reach it.
_WEBM = (b"\x1aE\xdf\xa3\x8fB\x86\x81\x01B\x82\x84webm"
         b"B\x87\x81\x02\x18S\x80g" + b"\x00" * 32)


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, _register_models, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51c.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    return TestClient(create_app())


def _auth(client, username="p51c_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ------------------------------------------------------------- documents

def test_document_plain_formats_and_hindi_filename(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    body = {"title": "मेरी रिपोर्ट 2026",
            "sections": [{"heading": "परिचय", "body": "नमस्ते Sangam."}],
            "rows": [["Name", "Marks"], ["Asha", 90]]}
    for fmt, needle in (("md", "# मेरी रिपोर्ट 2026"),
                        ("txt", "मेरी रिपोर्ट 2026"),
                        ("html", "<h1>मेरी रिपोर्ट 2026</h1>")):
        r = client.post("/api/skills/documents/generate", headers=h,
                        json={"format": fmt, **body})
        assert r.status_code == 200, r.text
        assert needle in r.text
        # The real Hindi name rides in filename*, marks intact.
        cd = r.headers["content-disposition"]
        assert "मेरी-रिपोर्ट-2026" in unquote(cd), cd
        assert "-------" not in cd
    r = client.post("/api/skills/documents/generate", headers=h,
                    json={"format": "docx", **body})
    assert r.status_code == 200 and len(r.content) > 0
    assert "मेरी-रिपोर्ट-2026" in unquote(
        r.headers["content-disposition"])
    r = client.post("/api/skills/documents/generate", headers=h,
                    json={"format": "exe", "title": "x"})
    assert r.status_code == 400
    assert "docx, xlsx, pptx, pdf, md, txt, html and csv" in r.json()["detail"]


def test_document_plain_edit_roundtrip(tmp_path, monkeypatch):
    import base64

    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    made = client.post("/api/skills/documents/generate", headers=h, json={
        "format": "md", "title": "Notes",
        "sections": [{"heading": "A", "body": "hello world"}]})
    edited = client.post("/api/skills/documents/edit", headers=h, json={
        "format": "md",
        "document_b64": base64.b64encode(made.content).decode(),
        "find": "world", "replace": "Sangam"})
    assert edited.status_code == 200, edited.text
    assert "hello Sangam" in edited.text
    assert edited.headers["x-sangam-replacements"] == "1"


# ------------------------------------------------- automation / workflow

def test_automation_run_delete_undo_journey(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/automations", headers=h, json={
        "name": "Daily hello", "trigger": "daily", "action": "chat",
        "config": {"task": "Say hello"}, "enabled": True})
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    run = client.post(f"/api/automations/{aid}/run", headers=h, json={})
    assert run.status_code == 200 and run.json()["status"] == "completed"
    assert client.delete(f"/api/automations/{aid}",
                         headers=h).status_code == 200
    entries = client.get("/api/undo", headers=h).json()["entries"]
    assert entries and entries[0]["action"] == "delete_automation"
    undone = client.post("/api/undo/last", headers=h, json={})
    assert undone.status_code == 200, undone.text
    names = [a["name"] for a in
             client.get("/api/automations", headers=h).json()["automations"]]
    assert "Daily hello" in names


def test_workflow_template_run_and_ai_plain_state(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/workflows/templates/greet-and-shout/instantiate",
                    headers=h, json={})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False  # never auto-activated
    wid = r.json()["id"]
    # SAFE-0 disabled-means-disabled: running a switched-off
    # workflow refuses plainly and creates no run.
    refused = client.post(f"/api/workflows/{wid}/run", headers=h,
                          json={"input": {"name": "Abhishek"}})
    assert refused.status_code == 409, refused.text
    detail = refused.json()["detail"]
    assert "is switched off, so it did not run" in detail
    assert "Switch it on first" in detail
    assert client.get(f"/api/workflows/{wid}/runs",
                      headers=h).json()["runs"] == []
    # Enable-then-run: switching it on (owner action) lets the
    # same run succeed.
    made = r.json()
    preview = client.get(f"/api/workflows/{wid}/effect-preview",
                         headers=h).json()
    enabled = client.put(f"/api/workflows/{wid}", headers=h, json={
        "name": made["name"], "definition": made["definition"],
        "trigger": made["trigger"], "enabled": True,
        "effect_ack_hash": preview.get("effect_ack_hash")})
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["enabled"] is True
    run = client.post(f"/api/workflows/{wid}/run", headers=h,
                      json={"input": {"name": "Abhishek"}})
    assert run.status_code == 202, run.text
    runs = client.get(f"/api/workflows/{wid}/runs",
                      headers=h).json()["runs"]
    assert runs[0]["status"] == "succeeded"
    assist = client.post("/api/workflows/ai-assist", headers=h, json={
        "mode": "draft", "description": "summarize my notes"})
    assert assist.status_code == 409
    assert "building by hand works without one" in assist.json()["detail"]


# ------------------------------------------------------------ media/design

def test_media_no_engine_plain_states(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/image/generate", headers=h,
                    json={"prompt": "a calm lake"})
    assert r.status_code == 503
    assert "nothing was made" in r.json()["detail"]
    for kind in ("video", "music"):
        r = client.post("/api/media-jobs", headers=h,
                        json={"kind": kind, "prompt": "waves"})
        assert r.status_code == 422, r.text
        assert "provider" in r.json()["detail"].lower()
    status = client.get("/api/media-gen/status", headers=h)
    assert status.status_code == 200
    assert status.json()["video"]["configured"] is False


# ------------------------------------------------------------------- voice

class _TranslateEngine:
    name = "fake-whisper"

    def transcribe(self, audio, filename="audio.webm", language=None,
                   task=None):
        text, _ = self.transcribe_with_language(
            audio, filename, language=language, task=task)
        return text

    def transcribe_with_language(self, audio, filename="audio.webm",
                                 language=None, task=None):
        if task == "translate":
            return "Please write a leave letter for tomorrow.", "hi"
        return "कल के लिए छुट्टी की चिट्ठी लिखो", "hi"


class _PlainEngine:
    name = "fake-plain"

    def transcribe(self, audio, filename="audio.webm", language=None):
        return "कल के लिए छुट्टी की चिट्ठी लिखो"

    def transcribe_with_language(self, audio, filename="audio.webm",
                                 language=None):
        return "कल के लिए छुट्टी की चिट्ठी लिखो", "hi"


def test_dictation_hindi_to_clean_english(tmp_path, monkeypatch):
    from backend.voice import service

    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setattr(service, "_stt", _TranslateEngine)
    r = client.post("/api/voice/stt", headers=h,
                    files={"file": ("note.webm", _WEBM, "audio/webm")},
                    data={"cleanup": "true", "language": "hi",
                          "translate_to_english": "true"})
    assert r.status_code == 200, r.text
    assert r.json()["text"] == "Please write a leave letter for tomorrow."
    assert r.json()["translated"] is True
    assert r.json()["language"] == "hi"


def test_dictation_engine_without_translation_is_honest(
        tmp_path, monkeypatch):
    from backend.voice import service

    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setattr(service, "_stt", _PlainEngine)
    r = client.post("/api/voice/stt", headers=h,
                    files={"file": ("note.webm", _WEBM, "audio/webm")},
                    data={"translate_to_english": "true"})
    assert r.status_code == 200, r.text
    assert r.json()["translated"] is False
    assert "exactly as heard" in r.json()["translation_note"]
    assert "छुट्टी" in r.json()["text"]  # words kept, never invented


def test_dictation_no_engine_plain_and_note_saved(tmp_path, monkeypatch):
    from backend.voice import service

    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setattr(service, "_stt", lambda: None)
    r = client.post("/api/voice/stt", headers=h,
                    files={"file": ("note.webm", _WEBM, "audio/webm")},
                    data={"translate_to_english": "true"})
    assert r.status_code == 503
    detail = r.json()["detail"]
    assert "voice typing is not set up" in detail
    assert "not sent anywhere" in detail
    assert "faster-whisper" not in detail and "VOICE_" not in detail
    # A voice note is still saved without a transcript — never lost,
    # never faked.
    note = client.post("/api/voice/notes", headers=h,
                       files={"file": ("n.webm", b"\x1aE\xdf\xa3\x8fB\x86\x81\x01B\x82\x84webmB\x87\x81\x02\x18S\x80gfake", "audio/webm")})
    assert note.status_code == 201, note.text
    assert note.json()["transcript"] is None
    assert note.json()["media"]["id"]


# ---------------------------------------------- telling / night / pairing

def test_telling_night_pairing_plain_states(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    what = client.get("/api/telling/what-needs-me", headers=h)
    assert what.status_code == 200
    assert "All clear" in what.json()["summary"]
    add = client.post("/api/night/queue", headers=h, json={
        "kind": "briefing", "title": "Morning brief"})
    assert add.status_code == 200 and add.json()["created"] is True
    report = client.get("/api/night/report", headers=h)
    assert report.status_code == 200 and report.json()["ok"] is True
    pair = client.post("/api/devices/pairing/start", headers=h, json={})
    assert pair.status_code == 403
    assert "LAN mode is off" in pair.json()["detail"]
    assert client.get("/pair").status_code == 200


def test_undo_create_note_not_blocked_by_scrubber(tmp_path, monkeypatch):
    """P51-C: the journal secret-scrubber redacted after_fingerprint,
    so undoing a just-created note always refused 'changed since'."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    created = client.post("/api/quick-notes", headers=h,
                          json={"title": "Mine", "body": "hello"})
    assert created.status_code == 201, created.text
    undone = client.post("/api/undo/last", headers=h, json={})
    assert undone.status_code == 200, undone.text
    notes = client.get("/api/quick-notes", headers=h).json()
    assert all(n["title"] != "Mine" for n in notes.get("notes", notes))
