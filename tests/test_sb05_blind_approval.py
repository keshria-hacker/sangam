"""SB-05 pins: SAFE-0 blind-approval surfaces + FO-4 persistence.

Markdown must not render working credential forms, link
destinations must be plainly visible, artifact frames must not
silently navigate inside Sangam chrome, and instant-command
exchanges must persist as real chats/messages (or be labelled
ephemeral). Frontend behaviour is pinned statically (the house
shape for JS); FO-4 persistence is exercised against the real API.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


# --- Markdown phishing forms -------------------------------------------

def test_markdown_sanitize_forbids_form_family():
    md = _read("mainfiles/frontend/js/shared/markdown.js")
    assert "FORBID_TAGS" in md
    for tag in ("form", "button", "select", "textarea", "label",
                "iframe", "object", "embed", "video", "audio"):
        assert f" {tag} " in md or f"'{tag} " in md, tag
    for attr in ("style", "action", "formaction", "ping"):
        assert attr in md, attr
    # Both renderers share the one config and the neutraliser.
    assert md.count("DOMPurify.sanitize(html, MD_SANITIZE)") == 2
    assert "neutralizeMarkdownForms(template.content)" in md


def test_markdown_inputs_neutralised_except_disabled_checkbox():
    md = _read("mainfiles/frontend/js/shared/markdown.js")
    assert "function neutralizeMarkdownForms" in md
    assert "type === 'checkbox'" in md
    assert "input.setAttribute('disabled', '')" in md
    assert "Password field removed" in md
    assert "replies cannot collect what you type" in md


# --- Hidden link destinations ------------------------------------------

def test_markdown_links_show_plain_destination():
    md = _read("mainfiles/frontend/js/shared/markdown.js")
    assert "md-link-host" in md  # visible host, not hover-only
    assert "Goes to ${url.host}" in md  # title on hover/long-press
    assert "the real site is ${url.host}" in md  # userinfo trick
    assert "look-alike name possible (punycode)" in md
    assert "not secure (http)" in md
    assert "a numeric address, not a named site" in md
    assert "Opens your mail app for" in md


def test_citations_show_host():
    view = _read("mainfiles/frontend/js/features/chat/message_view.js")
    assert "sourceHostMarkup" in view
    assert "citation-host" in view
    assert view.count("= sourceHostMarkup(url)") == 2  # citations + prompt sources


# --- Artifact frame navigation ------------------------------------------

def test_artifact_frames_cannot_silently_navigate():
    # CSP/guard script live in light artifact_ids.js (eager-safe);
    # the load-watch lives in the lazy KV bridge.
    bridge = (_read("mainfiles/frontend/js/shared/artifact_ids.js")
              + _read("mainfiles/frontend/js/shared/artifact_kv_bridge.js"))
    assert "form-action 'none'" in bridge
    assert "base-uri 'none'" in bridge
    assert "export function guardArtifactFrame" in bridge
    assert "tried to open another page" in bridge
    assert "Show the preview again" in bridge
    hub = _read("mainfiles/frontend/js/features/create/hub.js")
    assert "buildArtifactSrcdoc(content, null)" in hub  # non-KV path guarded too
    assert "guardArtifactFrame(frame)" in hub
    react = _read("mainfiles/frontend/js/shared/react_artifact.js")
    assert "ARTIFACT_FRAME_CSP" in react and "guardArtifactFrame(frame)" in react
    view = _read("mainfiles/frontend/js/features/chat/message_view.js")
    assert "artifactGuardScript() + embed.html" in view  # tool embed


# --- FO-4: instant exchanges persist ------------------------------------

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
                        f"sqlite+aiosqlite:///{tmp_path}/sb05.db")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="sb05demo"):
    r = client.post("/api/auth/register",
                    json={"username": username,
                          "password": "Demo-Password-123"})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


def test_instant_exchange_persists_as_real_chat(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/voice/instant-command", headers=h, json={
        "text": "10 + 5", "persist_exchange": True})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["handled"] is True and body["persisted"] is True
    chat_id = body["chat_id"]
    assert len(body["message_ids"]) == 2 and body["history_revision"]
    # Sidebar/reload truth: the chat and both messages are really there.
    chat = client.get(f"/api/chats/{chat_id}", headers=h)
    assert chat.status_code == 200, chat.text
    messages = chat.json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[0]["content"] == "10 + 5"
    assert "15" in messages[1]["content"]
    assert "Instant command, no model used" in messages[1]["content"]
    listing = client.get("/api/chats", headers=h)
    assert chat_id in listing.text


def test_instant_exchange_appends_to_existing_chat(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    first = client.post("/api/voice/instant-command", headers=h, json={
        "text": "10 + 5", "persist_exchange": True}).json()
    second = client.post("/api/voice/instant-command", headers=h, json={
        "text": "20 + 5", "persist_exchange": True,
        "chat_id": first["chat_id"]}).json()
    assert second["persisted"] is True
    assert second["chat_id"] == first["chat_id"]
    assert second["history_revision"] != first["history_revision"]
    chat = client.get(f"/api/chats/{first['chat_id']}", headers=h).json()
    assert len(chat["messages"]) == 4


def test_instant_without_persist_flag_creates_no_chat(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/voice/instant-command", headers=h,
                    json={"text": "10 + 5"})
    assert r.json()["handled"] is True
    assert "persisted" not in r.json()
    assert client.get("/api/chats", headers=h).json() in ([], {"chats": []}) \
        or "10 + 5" not in client.get("/api/chats", headers=h).text


def test_instant_persist_to_missing_chat_is_plain(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/voice/instant-command", headers=h, json={
        "text": "10 + 5", "persist_exchange": True,
        "chat_id": "missingchat1"})
    body = r.json()
    assert body["handled"] is True and body["persisted"] is False
    assert "not saved" in body["persist_error"]


def test_instant_note_replay_persists_exchange_once(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    payload = {"text": "note: sb05 persisted note",
               "idempotency_key": "sb05-note-1",
               "persist_exchange": True}
    bodies = [client.post("/api/voice/instant-command", headers=h,
                          json=payload).json() for _ in range(2)]
    assert all(b["persisted"] is True for b in bodies)
    assert bodies[0]["chat_id"] == bodies[1]["chat_id"]
    chat = client.get(f"/api/chats/{bodies[0]['chat_id']}",
                      headers=h).json()
    assert len(chat["messages"]) == 2  # replay did not duplicate


def test_frontend_labels_ephemeral_exchanges():
    chat = _read("mainfiles/frontend/js/features/chat/chat.js")
    assert "persist: !temporaryMode" in chat
    instant_labels = _read("mainfiles/frontend/js/features/chat/instant_commands.js")
    assert "Temporary chat — this exchange is not saved." in instant_labels
    assert "could not be saved to history" in instant_labels
    assert "settled.note" in chat
    instant = _read("mainfiles/frontend/js/features/chat/instant_commands.js")
    assert "persist_exchange: Boolean(persist)" in instant
