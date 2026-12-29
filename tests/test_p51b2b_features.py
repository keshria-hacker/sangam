"""P51 batch2 agent B: every feature end-to-end, no model + small model.

Customer journeys probed: 617 parameterless GETs (0x 500), empty-body
mutations (0x 500 in the probed prefix), documents/office, automation/
workflows, image/audio/video/design, voice/telling/undo/night, mobile
QR, settings operable. Defects fixed here: CSV document format was
refused, a damaged image passed upload and failed in every later tool,
image-describe leaked raw provider error text, the missing/damaged
secret-key errors handed the customer a Python command, and the
automation cron refusal never showed what a cron trigger looks like.
"""
from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    import asyncio

    from backend.config import settings
    from backend.database import Base, _register_models, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b2b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    return TestClient(create_app())


def _auth(client, username="p51b2b_user"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_csv_document_hindi_formula_guard_and_edit(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/skills/documents/generate", headers=h, json={
        "format": "csv", "title": "मेरी रिपोर्ट",
        "rows": [["नाम", "अंक"], ["आशा", 90], ["=2+2", "@SUM(A1)"],
                 ["a,b", 'say "hi"']]})
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"\xef\xbb\xbf")  # Excel reads Hindi
    text = r.content.decode("utf-8-sig")
    assert "नाम,अंक" in text and "आशा,90" in text
    # Words stay words: no cell becomes a formula the user never wrote.
    assert "'=2+2" in text and "'@SUM(A1)" in text
    assert '"a,b"' in text and '""hi""' in text
    edited = client.post("/api/skills/documents/edit", headers=h, json={
        "format": "csv",
        "document_b64": base64.b64encode(r.content).decode(),
        "find": "आशा", "replace": "मीरा"})
    assert edited.status_code == 200, edited.text
    assert "मीरा,90" in edited.content.decode("utf-8-sig")
    assert edited.headers["x-sangam-replacements"] == "1"


def test_damaged_image_refused_at_upload_valid_accepted(
        tmp_path, monkeypatch, real_pil):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    # Valid PNG header, broken body: used to upload fine, then fail
    # in every tool that opened it.
    damaged = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
        "Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=")
    r = client.post("/api/media/upload", headers=h, files={
        "file": ("dot.png", damaged, "image/png")})
    assert r.status_code == 415, r.text
    assert "damaged" in r.json()["detail"]
    ok = client.post("/api/media/upload", headers=h, files={
        "file": ("dot.png", base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGM8UaHBgA0wYRUdtBIAHicBeAYWg8oAAAAASUVORK5CYII="), "image/png")})
    assert ok.status_code == 200, ok.text
    assert ok.json()["kind"] == "image"


def test_secret_key_errors_are_plain_and_fail_closed(
        tmp_path, monkeypatch):
    from backend import security
    from backend.config import settings

    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setattr(settings, "MASTER_KEY", "")
    security._get_fernet.cache_clear()
    try:
        # A hand-built workflow needs its webhook secret encrypted:
        # without the key it must refuse plainly, never save unsafe.
        r = client.post("/api/workflows", headers=h, json={
            "name": "mine",
            "definition": {"nodes": [{"id": "a", "type": "text",
                                      "config": {"template": "Hi"}}],
                           "edges": []}})
        assert r.status_code == 503, r.text
        detail = r.json()["detail"]
        assert "secret-keeping key is not set up" in detail
        assert "python" not in detail.lower()
        assert "MASTER_KEY" not in detail
        monkeypatch.setattr(settings, "MASTER_KEY", "not-a-real-key")
        security._get_fernet.cache_clear()
        r = client.post("/api/workflows", headers=h, json={
            "name": "mine",
            "definition": {"nodes": [{"id": "a", "type": "text",
                                      "config": {"template": "Hi"}}],
                           "edges": []}})
        assert r.status_code == 503, r.text
        assert "secret-keeping key is damaged" in r.json()["detail"]
    finally:
        security._get_fernet.cache_clear()


def test_automation_cron_refusal_shows_example(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/automations", headers=h, json={
        "name": "x", "trigger": "cron", "action": "chat",
        "config": {"task": "hi", "message": "hi"}})
    assert r.status_code == 422, r.text
    assert '"daily 7am"' in r.json()["detail"]
    ok = client.post("/api/automations", headers=h, json={
        "name": "nine", "trigger": "daily 7am", "action": "chat",
        "config": {"task": "hi", "message": "hi"}, "enabled": False})
    assert ok.status_code == 201, ok.text


def test_settings_operable_and_pairing_plain(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    put = client.put("/api/user/settings", headers=h,
                     json={"settings": {"theme": "dark"}})
    assert put.status_code == 200, put.text
    got = client.get("/api/user/settings", headers=h).json()["settings"]
    assert got["theme"] == "dark"
    bad = client.put("/api/user/settings", headers=h,
                     json={"settings": {"theme": 12345}})
    assert bad.status_code == 422
    assert "Some settings could not be accepted" in bad.json()["detail"]
    assert "theme" not in bad.json()["detail"]
    # Data export -> import round-trip actually applies settings.
    exported = client.get("/api/user/data-export", headers=h).json()
    assert exported["settings"]["theme"] == "dark"
    client.put("/api/user/settings", headers=h,
               json={"settings": {"theme": "light"}})
    imported = client.post("/api/user/data-import", headers=h,
                           json=exported)
    assert imported.status_code == 200, imported.text
    assert "theme" in imported.json()["applied"]
    assert client.get("/api/user/settings", headers=h
                      ).json()["settings"]["theme"] == "dark"
    # Mobile QR: LAN off is a plain refusal; /pair page serves.
    pair = client.post("/api/devices/pairing/start", headers=h, json={})
    assert pair.status_code == 403
    assert "LAN mode is off" in pair.json()["detail"]
    assert client.get("/pair").status_code == 200


def test_design_exports_and_media_plain_states(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    svg = client.post("/api/posters/export-svg", headers=h, json={
        "design": {"title": "Hello", "width": 800, "height": 600}})
    assert svg.status_code == 200 and "<svg" in svg.text
    lint = client.post("/api/diagrams/lint", headers=h,
                       json={"mermaid": "graph TD; A-->B"})
    assert lint.status_code == 200 and "issues" in lint.json()
    # No image engine: plain, nothing made, no jargon command.
    b64 = "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGM8UaHBgA0wYRUdtBIAHicBeAYWg8oAAAAASUVORK5CYII="
    up = client.post("/api/image/upscale", headers=h,
                     json={"image_b64": b64})
    assert up.status_code == 422, up.text
    assert "nothing was made" in up.json()["detail"].lower()
    # Voice/telling/night/undo plain states stay plain.
    tts = client.post("/api/voice/tts", headers=h,
                      json={"text": "Namaste"})
    assert tts.status_code == 503
    assert "nothing was spoken" in tts.json()["detail"]
    assert "All clear" in client.get(
        "/api/telling/what-needs-me", headers=h).json()["summary"]
    undo = client.post("/api/undo/last", headers=h, json={})
    assert undo.status_code == 409
    assert "nothing to undo" in undo.json()["detail"]
