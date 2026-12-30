"""REF-11 backend dedup: one implementation per merged pair.

Proves, live against TestClient, that each deduplicated pair shares one
implementation (a patch to the shared helper changes BOTH endpoints —
the test fails if a second copy returns), that every old path still
resolves with its old shape, and that the unified behaviours hold:
same file, same verdict in both upload pipelines; the file-serve
gates stay as decided (visible_to view, owner-only download).
"""
from __future__ import annotations

import base64
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
TXT = b"Hello Sangam probe world.\nSecond line.\n"
# Multi-word Capitalized phrases: the heuristic fallback extracts these.
HEURISTIC_TEXT = "Alice Smith works at Acme Corporation in New York City."


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401 — registers tables
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="ref11_user", password="StrongPass123!"):
    creds = {"username": username, "password": password}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _upload_files(client, headers, name, content, mime):
    return client.post("/api/files", files={"file": (name, content, mime)}, headers=headers)


def _upload_media(client, headers, name, content, mime):
    return client.post("/api/media/upload", files={"file": (name, content, mime)}, headers=headers)


# ---------------------------------------------------------------------------
# Route table (re-proven live: 589 per prefix, 0 exact duplicates)
# ---------------------------------------------------------------------------

def test_route_table_no_exact_duplicates_and_alias_symmetric(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        spec = client.get("/openapi.json").json()
    paths = spec["paths"]
    api = sorted(p[4:] for p in paths if p.startswith("/api/") and not p.startswith("/api/v1"))
    v1 = sorted(p[7:] for p in paths if p.startswith("/api/v1/"))
    # P8-CONN-1 Ollama inbound is a wire protocol with fixed paths
    # (/api/tags, /api/chat, /api/generate) mounted at the app root —
    # it has no /api/v1 twin by design, like /v1 and /mcp. Everything
    # else must mirror exactly. (/api/version is the app endpoint and
    # does have its twin; P8-FIX-3 removed the duplicate Ollama one.)
    ollama_protocol = ["/tags", "/chat", "/generate"]
    assert [p for p in api if p not in ollama_protocol] == v1, \
        "every /api path must have an identical /api/v1 twin"
    assert all(f"/api{p}" in paths for p in ollama_protocol)
    # OpenAPI counts unique paths (methods collapsed, schema-excluded
    # routes omitted): 519 live here vs the 565 decorator count in the
    # survey — different counting rules, not a shrinkage. The guard is
    # the symmetry above plus the in-scope paths below.
    assert len(api) >= 500, f"route table shrank unexpectedly: {len(api)} /api paths"
    for want in ("/memory/extract", "/memory/entities/extract",
                 "/files/{file_id}/preview", "/files/{file_id}/view",
                 "/files/{file_id}/download", "/media/upload",
                 "/providers", "/providers/status",
                 "/models", "/models/catalogue",
                 "/chats/{chat_id}/export", "/projects/{project_id}/export"):
        assert f"/api{want}" in paths, want
        assert f"/api/v1{want}" in paths, f"/api/v1{want}"


# ---------------------------------------------------------------------------
# (a) memory extraction: one shared core, both paths, unchanged shapes
# ---------------------------------------------------------------------------

def test_extract_endpoints_share_one_core(tmp_path, monkeypatch):
    """Patching the shared core changes BOTH endpoints — fails if a
    second copy of the extraction code returns."""
    from backend.api_routes import memory_v2_routes
    from fastapi import HTTPException

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)

    async def _boom(*args, **kwargs):
        raise HTTPException(status_code=503, detail="shared-core-probe")

    monkeypatch.setattr(memory_v2_routes, "_run_extraction", _boom)
    for path in ("/api/memory/extract", "/api/memory/entities/extract"):
        r = client.post(path, json={"text": HEURISTIC_TEXT}, headers=h)
        assert r.status_code == 503, (path, r.text)
        assert r.json()["detail"] == "shared-core-probe"


def test_extract_facts_shape_and_entities_shape(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    # No model configured: facts endpoint is empty + model_used=false;
    # entities endpoint runs the labelled heuristic fallback.
    r = client.post("/api/memory/extract", json={"text": HEURISTIC_TEXT}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {"facts": [], "entities": [], "relations": [],
                        "saved": [], "model_used": False, "recipient": None}
    r = client.post("/api/memory/entities/extract", json={"text": HEURISTIC_TEXT}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["fallback"] == "heuristic-capitalized"
    assert body["model_used"] is False
    assert {e["name"] for e in body["entities"]} == {
        "Alice Smith", "Acme Corporation", "New York City"}
    assert body["relations"] == []
    # Both reject an empty request the same way.
    for path in ("/api/memory/extract", "/api/memory/entities/extract"):
        assert client.post(path, json={}, headers=h).status_code == 422


def test_extract_with_mock_model_upserts_and_saves(tmp_path, monkeypatch):
    """One mocked LLM call drives both endpoints' outputs."""
    import json as _json

    from backend.memory import extract_llm

    canned = _json.dumps({
        "facts": ["Alice Smith works at Acme Corporation."],
        "entities": [{"name": "Alice Smith", "kind": "person"},
                     {"name": "Acme Corporation", "kind": "organization"}],
        "relations": [{"subject": "Alice Smith", "predicate": "works at",
                       "object": "Acme Corporation"}],
    })

    async def _fake_complete(db, messages, max_tokens=2000, user_id=None):
        return canned

    monkeypatch.setattr(extract_llm, "complete_text", _fake_complete)
    # complete_text_with_recipient calls complete_text then resolves the
    # default model id; with no model configured that returns None, so
    # the recipient is None — the extraction still runs on the text.
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/memory/extract",
                    json={"text": HEURISTIC_TEXT, "chat_id": "chat12345678"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["model_used"] is True
    assert body["facts"] == ["Alice Smith works at Acme Corporation."]
    assert len(body["saved"]) == 1
    r = client.post("/api/memory/entities/extract", json={"text": HEURISTIC_TEXT}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["model_used"] is True
    assert {e["name"] for e in body["entities"]} == {"Alice Smith", "Acme Corporation"}
    assert len(body["relations"]) == 1
    assert len(body["saved_facts"]) == 1  # the same saved fact, counted once


# ---------------------------------------------------------------------------
# (b) file preview / view / download: one serve helper, decided gates
# ---------------------------------------------------------------------------

def test_file_serve_shares_one_helper(tmp_path, monkeypatch):
    """Patching the shared serve helper changes BOTH view and download."""
    from backend.api_routes import files_routes
    from fastapi import HTTPException

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    up = _upload_files(client, h, "probe.png", PNG_1X1, "image/png")
    assert up.status_code == 200, up.text
    fid = up.json()["file_id"]

    async def _boom(record, *, inline):
        raise HTTPException(status_code=503, detail="shared-serve-probe")

    monkeypatch.setattr(files_routes, "_serve_original_upload", _boom)
    for path in (f"/api/files/{fid}/view", f"/api/files/{fid}/download"):
        r = client.get(path, headers=h)
        assert r.status_code == 503, (path, r.text)
        assert r.json()["detail"] == "shared-serve-probe"


def test_file_serve_gates_stay_as_decided(tmp_path, monkeypatch):
    """The decided gate split (SG-0094/SG-0147), proven on both kinds of row:
    an owned file is invisible to another account everywhere (view,
    preview, download all 404); a legacy (ownerless) file is viewable
    and previewable by every account but downloadable by no one —
    view is ``visible_to``, download is owner-only."""
    import asyncio
    import secrets
    import sqlite3

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    client = _api_client(tmp_path, monkeypatch)
    owner_h = _auth(client, "ref11_owner")
    # Single-user app: a second account cannot register via the API
    # ("An account already exists"), so seed it directly, as
    # test_chat_export.py does for its reader account — and log it in
    # on a separate TestClient, because login rotates the shared CSRF
    # cookie and would invalidate the owner's header token.
    other = {"username": "ref11_other", "password": "OtherPass123!"}

    async def _seed_other():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=other["username"], password_salt=salt,
                        password_hash=_hash_password(other["password"], salt)))
            await db.commit()

    asyncio.run(_seed_other())
    other_client = TestClient(client.app)
    other_h = _auth(other_client, "ref11_other", "OtherPass123!")
    up = _upload_files(client, owner_h, "probe.png", PNG_1X1, "image/png")
    assert up.status_code == 200, up.text
    fid = up.json()["file_id"]
    for path in (f"/api/files/{fid}/view", f"/api/files/{fid}/preview",
                 f"/api/files/{fid}/download"):
        assert client.get(path, headers=owner_h).status_code == 200, path
        assert other_client.get(path, headers=other_h).status_code == 404, path

    # Make the row legacy (ownerless) in place, as pre-scoping rows are.
    db_path = tmp_path / "test.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE uploaded_files SET owner_id=NULL WHERE id=?", (fid,))
        conn.commit()
    assert other_client.get(f"/api/files/{fid}/view", headers=other_h).status_code == 200
    assert other_client.get(f"/api/files/{fid}/preview", headers=other_h).status_code == 200
    r = other_client.get(f"/api/files/{fid}/download", headers=other_h)
    assert r.status_code == 404
    assert r.json()["detail"] == "Original file is unavailable"
    r = client.get(f"/api/files/{fid}/download", headers=owner_h)
    assert r.status_code == 404
    assert r.json()["detail"] == "Original file is unavailable"


def test_file_view_rejects_non_viewable_and_missing(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    txt = _upload_files(client, h, "notes.txt", TXT, "text/plain")
    assert txt.status_code == 200, txt.text
    fid = txt.json()["file_id"]
    r = client.get(f"/api/files/{fid}/view", headers=h)
    assert r.status_code == 400
    assert "No rendered view for .txt files" in r.json()["detail"]
    assert client.get("/api/files/000000000000/view", headers=h).status_code == 404
    assert client.get("/api/files/000000000000/download", headers=h).status_code == 404


# ---------------------------------------------------------------------------
# (c) upload pipelines: one validation helper, same file same verdict
# ---------------------------------------------------------------------------

def test_uploads_share_one_validator(tmp_path, monkeypatch):
    """Patching the shared validator changes BOTH upload endpoints."""
    from backend.api_routes import common
    from fastapi import HTTPException

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)

    async def _boom(*args, **kwargs):
        raise HTTPException(status_code=503, detail="shared-validate-probe")

    # The route modules import the helper by value, so patch each
    # module's reference: if either endpoint kept its own inline copy,
    # its patch would not change its behaviour and this fails.
    from backend.api_routes import files_routes, media_routes
    monkeypatch.setattr(files_routes, "validate_upload_file", _boom)
    monkeypatch.setattr(media_routes, "validate_upload_file", _boom)
    assert _upload_files(client, h, "a.txt", TXT, "text/plain").status_code == 503
    assert _upload_media(client, h, "a.png", PNG_1X1, "image/png").status_code == 503
    assert common.validate_upload_file is not _boom  # the helper itself is untouched


def test_upload_parity_same_file_same_verdict(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    # A real PNG is accepted by both.
    assert _upload_files(client, h, "probe.png", PNG_1X1, "image/png").status_code == 200
    assert _upload_media(client, h, "probe.png", PNG_1X1, "image/png").status_code == 200
    # Text bytes as .png are 415'd by BOTH now (before: files accepted).
    for post in (_upload_files, _upload_media):
        r = post(client, h, "fake.png", TXT, "image/png")
        assert r.status_code == 415, (post.__name__, r.text)
    # A .zip is 415'd by both, each with its plain sentence (the
    # accepted-extension list is internal detail, not shown; the
    # Files hint about archives rides along).
    for post, noun in ((_upload_files, "file"), (_upload_media, "media")):
        r = post(client, h, "a.zip", b"PK\x03\x04" + b"\x00" * 100, "application/zip")
        assert r.status_code == 415, (post.__name__, r.text)
        choose = "Choose a different file, then try again."
        expected = f"That {noun} type is not supported here. {choose}"
        if noun == "file":
            expected += " Archives (.zip) are not supported as files."
        assert r.json()["detail"] == expected, (post.__name__, r.text)
        assert ".png" not in r.json()["detail"]
    # Source-text uploads still pass the (now live) magic check.
    assert _upload_files(client, h, "notes.md", b"# Title\n\ntext\n", "text/plain").status_code == 200
    assert _upload_files(client, h, "app.py", b"def hello():\n    return 1\n", "text/plain").status_code == 200
    assert _upload_files(client, h, "notes.txt", TXT, "text/plain").status_code == 200


def test_upload_content_length_handling_unified(tmp_path, monkeypatch):
    """Malformed/negative/oversize Content-Length: 400/400/413 on BOTH
    endpoints (before: media silently ignored malformed values)."""

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)

    # Via TestClient the header reaches the app (no h11 in the way), so
    # the app-level D-STAB6-4 handling is what answers.
    def _raw(path, content_length):
        # TestClient passes headers through; the multipart body is small.
        return client.post(path, headers={**h, "Content-Length": str(content_length)},
                           files={"file": ("probe.png", PNG_1X1, "image/png")})

    for path in ("/api/files", "/api/media/upload"):
        r = _raw(path, "not-a-number")
        assert r.status_code == 400, (path, r.text)
        # P14-STRESS: the global body-cap middleware now answers first,
        # in plain language, before the upload handlers see the header.
        assert "The request length header is not valid" in r.json()["detail"]
        r = _raw(path, -5)
        assert r.status_code == 400, (path, r.text)
        r = _raw(path, 26 * 1024 * 1024)
        assert r.status_code == 413, (path, r.text)
        assert "too large to upload (over 25 MB)" in r.json()["detail"]


def test_upload_empty_and_media_only_types(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    # Empty media upload is still 400; an empty .txt is still a valid
    # empty document for Files.
    assert _upload_media(client, h, "e.png", b"", "image/png").status_code == 400
    assert _upload_files(client, h, "empty.txt", b"", "text/plain").status_code == 200
    # Audio is media-only by design (allowlist split, not a parity bug).
    # Use a real WAV (wave module) — a hand-made ID3 header is not a
    # real mp3 and libmagic rightly reports application/octet-stream.
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 800)
    assert _upload_media(client, h, "a.wav", buf.getvalue(), "audio/wav").status_code == 200
    assert _upload_files(client, h, "a.wav", buf.getvalue(), "audio/wav").status_code == 415


def test_magic_validator_is_live_and_degrades(tmp_path, monkeypatch):
    """REF-11 A1: _get_magic() now returns an instance (it never did);
    with libmagic unavailable the uploads still work (extension-only)."""
    from backend.api_routes import common

    magic = common._get_magic()
    assert magic is not None, "libmagic is installed in this env; the helper must find it"
    assert magic.from_buffer(b"hello") == "text/plain"
    assert common.MAGIC_AVAILABLE is True

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setattr(common, "_get_magic", lambda: None)
    # Files/media route modules call common._get_magic via their own
    # imported reference... they import validate_upload_file, which
    # reads the module-global _get_magic at call time, so this patch
    # takes effect for both endpoints.
    assert _upload_files(client, h, "probe.png", PNG_1X1, "image/png").status_code == 200
    assert _upload_media(client, h, "probe.png", PNG_1X1, "image/png").status_code == 200


# ---------------------------------------------------------------------------
# (d) providers / models: the distinction is labelled in response + docs
# ---------------------------------------------------------------------------

def test_providers_status_note_and_catalogue_note(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.get("/api/providers/status", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "providers" in body
    assert "note" in body
    assert "GET /providers" in body["note"]
    assert "reachab" in body["note"].lower()
    r = client.get("/api/models/catalogue", headers=h)
    assert r.status_code == 200, r.text
    assert "GET /models" in r.json()["note"]
    assert "not live measurements" in r.json()["note"]
    # The list endpoints keep their shapes (bare lists).
    assert client.get("/api/providers", headers=h).json() == []
    assert client.get("/api/models", headers=h).json() == []


def test_providers_models_openapi_labels_the_distinction(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        spec = client.get("/openapi.json").json()
    get = spec["paths"]["/api/providers"]["get"]
    assert "reachab" in (get.get("description") or "").lower()
    assert "/providers/status" in (get.get("description") or "")
    status = spec["paths"]["/api/providers/status"]["get"]
    assert "circuit" in (status.get("description") or "").lower()
    assert "/providers" in (status.get("description") or "")
    models = spec["paths"]["/api/models"]["get"]
    assert "live" in (models.get("description") or "").lower()
    assert "/models/catalogue" in (models.get("description") or "")
    catalogue = spec["paths"]["/api/models/catalogue"]["get"]
    assert "catalogue" in (catalogue.get("description") or "").lower()
    assert "/models" in (catalogue.get("description") or "")


# ---------------------------------------------------------------------------
# (e) export transcript: one serialiser, both exports, round-trip intact
# ---------------------------------------------------------------------------

def _make_chat_with_messages(client, headers):
    r = client.post("/api/chats", json={"title": "Probe chat", "model": "ollama:test-model"},
                    headers=headers)
    assert r.status_code == 200, r.text
    chat_id = r.json()["id"]
    r = client.post(f"/api/chats/{chat_id}/messages", json={"messages": [
        {"role": "user", "content": "Hello, what is 2+2?"},
        {"role": "assistant", "content": "2+2 is 4."},
    ]}, headers=headers)
    assert r.status_code == 200, r.text
    return chat_id


def test_exports_share_one_serialiser(tmp_path, monkeypatch):
    """Patching the shared serialiser changes BOTH exports — fails if
    either export kept its own transcript-building copy."""
    from backend import transcript

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    chat_id = _make_chat_with_messages(client, h)
    project = client.post("/api/projects", json={"name": "Probe project"}, headers=h)
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    assert client.put(f"/api/projects/{project_id}/chats/{chat_id}",
                      json={"include": True}, headers=h).status_code == 200

    sentinel = {"id": "sentinel", "role": "user", "content": "shared-serialiser-probe",
                "model": None, "created_at": None, "file_ids": [], "media": []}
    monkeypatch.setattr(transcript, "serialise_transcript_message", lambda _row: dict(sentinel))
    from backend.api_routes import chats_routes, projects_routes
    monkeypatch.setattr(chats_routes, "serialise_transcript_message", lambda _row: dict(sentinel))
    monkeypatch.setattr(projects_routes, "serialise_transcript_message", lambda _row: dict(sentinel))

    chat_json = client.get(f"/api/chats/{chat_id}/export", params={"format": "json"}, headers=h).json()
    assert chat_json["messages"] == [sentinel, sentinel]
    project_json = client.get(f"/api/projects/{project_id}/export", headers=h).json()
    assert project_json["conversations"][0]["messages"] == [sentinel, sentinel]


def test_chat_and_project_exports_agree_message_for_message(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    chat_id = _make_chat_with_messages(client, h)
    project = client.post("/api/projects", json={"name": "Probe project"}, headers=h)
    project_id = project.json()["id"]
    assert client.put(f"/api/projects/{project_id}/chats/{chat_id}",
                      json={"include": True}, headers=h).status_code == 200

    chat_json = client.get(f"/api/chats/{chat_id}/export", params={"format": "json"}, headers=h).json()
    project_json = client.get(f"/api/projects/{project_id}/export", headers=h).json()
    assert project_json["conversations"][0]["messages"] == chat_json["messages"]
    assert chat_json["messages"][0]["content"] == "Hello, what is 2+2?"
    assert set(chat_json["messages"][0]) == {"id", "role", "content", "model",
                                             "created_at", "file_ids", "media"}
    # Markdown export is a different format and is unchanged.
    md = client.get(f"/api/chats/{chat_id}/export", params={"format": "markdown"}, headers=h)
    assert md.status_code == 200
    assert "# Probe chat" in md.text and "2+2 is 4." in md.text


def test_project_export_round_trip_with_richer_messages(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    chat_id = _make_chat_with_messages(client, h)
    project = client.post("/api/projects", json={"name": "Probe project"}, headers=h)
    project_id = project.json()["id"]
    assert client.put(f"/api/projects/{project_id}/chats/{chat_id}",
                      json={"include": True}, headers=h).status_code == 200
    snapshot = client.get(f"/api/projects/{project_id}/export", headers=h)
    assert snapshot.status_code == 200, snapshot.text
    r = client.post("/api/projects/import", content=snapshot.content, headers=h)
    assert r.status_code == 201, r.text
    restored_id = r.json()["project"]["id"]
    restored = client.get(f"/api/projects/{restored_id}/export", headers=h).json()
    assert len(restored["conversations"]) == 1
    assert [m["content"] for m in restored["conversations"][0]["messages"]] == [
        "Hello, what is 2+2?", "2+2 is 4."]
