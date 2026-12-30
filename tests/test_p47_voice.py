"""P47-VOICE: voice session = chat pipeline spoken aloud.

Pins: (1) voice tool set == chat tool set modulo the recorded
conditional chart pair (conditional in both modes); (2) every
chat-approval-gated tool is sensitive for voice (spoken yes alone
never decides it); (3) spoken yes/no parsing is strict; (4) the
approval-decision endpoint applies ordinary decisions exactly once
and refuses sensitive/ambiguous ones without deciding; (5) wake
word + live speech-to-speech are honestly unavailable; (6) frontend
wiring (session, captions, barge-in, dictation-anywhere, approval
by voice) is present. STT/TTS are fakes — no engine, no key.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

# P51B124-F: real-shaped webm (EBML header + Segment) — a heard
# recording is container-checked before the engine, so fake
# bytes no longer reach it.
_WEBM = (b"\x1aE\xdf\xa3\x8fB\x86\x81\x01B\x82\x84webm"
         b"B\x87\x81\x02\x18S\x80g" + b"\x00" * 32)

from backend.voice.session import (  # noqa: E402
    CONDITIONAL_TOOLS,
    WAKE_WORD,
    is_sensitive_tool,
    parse_spoken_decision,
    session_capabilities,
    voice_tool_manifest,
)


def _chat_tool_names():
    from backend.tools.builtin import register_builtin_tools
    from backend.tools.registry import registry

    register_builtin_tools()
    return {t.name for t in registry.get_enabled()}


# --- tool parity ------------------------------------------------------

def test_voice_tools_equal_chat_tools():
    chat = _chat_tool_names()
    manifest = voice_tool_manifest(chat)
    assert set(manifest["tools"]) == chat
    assert manifest["tool_count"] == len(chat) >= 60
    assert manifest["same_as_chat"] is True
    # The only recorded exception: chart tools, conditional in BOTH
    # modes (offered when the turn asks for a chart).
    assert set(manifest["conditional_tools"]) == set(CONDITIONAL_TOOLS) & chat
    from backend.tools.charts import CHART_MIMES

    assert set(CONDITIONAL_TOOLS) == set(CHART_MIMES)


def test_manifest_is_derived_not_a_copied_allowlist():
    manifest = voice_tool_manifest(["web_search", "brand_new_tool"])
    assert manifest["tools"] == ["brand_new_tool", "web_search"]


def test_every_chat_gated_tool_is_sensitive_for_voice():
    from backend.providers import CHAT_APPROVAL_TOOLS

    for tool in CHAT_APPROVAL_TOOLS:
        assert is_sensitive_tool(tool), tool
    for tool in ("delete_anything", "publish_x", "send_email",
                 "run_bash", "execute_code"):
        assert is_sensitive_tool(tool), tool
    for tool in ("web_search", "create_note", "write_file", "read_file"):
        assert not is_sensitive_tool(tool), tool


# --- spoken decision parsing ------------------------------------------

@pytest.mark.parametrize("heard", ["yes", "Yes.", "yeah", "allow",
                                   "go ahead", "do it", "yes please"])
def test_clear_yes(heard):
    assert parse_spoken_decision(heard) is True


@pytest.mark.parametrize("heard", ["no", "No!", "deny", "stop",
                                   "cancel", "don't", "no thanks"])
def test_clear_no(heard):
    assert parse_spoken_decision(heard) is False


@pytest.mark.parametrize("heard", [
    "", "maybe", "yes but wait", "yes no", "I think yes probably",
    "delete the file", "yes delete it please now", None,
])
def test_unclear_speech_decides_nothing(heard):
    assert parse_spoken_decision(heard) is None


# --- honest gaps --------------------------------------------------------

def test_wake_word_and_realtime_not_faked():
    assert WAKE_WORD["available"] is False
    assert "not on-device" in WAKE_WORD["reason"]
    caps = session_capabilities()
    assert caps["live_speech_to_speech"] is False
    assert caps["voice_cloning"] is False
    assert caps["spoken_replies_by_default_in_session"] is True
    assert caps["captions"] is True


# --- API ----------------------------------------------------------------

class _FakeTTS:
    name = "fake-tts"

    def is_available(self):
        return True

    def synthesize(self, _text, _voice_id=None):
        return b"RIFFfake-wav", "audio/wav"

    def list_voices(self):
        return []


class _FakeSTT:
    name = "fake-stt"

    def is_available(self):
        return True

    def transcribe(self, _audio, _filename="audio.webm"):
        return "make a note about the meeting"


def _api_client(tmp_path, monkeypatch):
    import asyncio

    import backend.voice.service as svc_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(svc_mod, "resolve_tts_engine", lambda _cfg: _FakeTTS())
    monkeypatch.setattr(svc_mod, "resolve_stt_engine", lambda _cfg: _FakeSTT())
    monkeypatch.setattr(settings, "FEATURE_VOICE", True)
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    svc_mod.reset_voice_for_testing()
    return TestClient(create_app())


def _auth(client, username="p47_voice_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return ({"Authorization": f"Bearer {data['access_token']}",
             "X-CSRF-Token": data["csrf_token"]}, data)


def _user_id(client, headers, username="p47_voice_user"):
    # /auth/me deliberately returns no id; read it from the isolated
    # test DB the way other suites seed owner-scoped rows.
    import asyncio

    from backend.database import get_engine
    from backend.models import User
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession

    async def _lookup():
        async with AsyncSession(get_engine()) as db:
            user = (await db.execute(
                select(User).where(User.username == username))).scalar_one()
            return user.id

    return asyncio.run(_lookup())


def test_manifest_endpoint_matches_chat_registry(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers, _ = _auth(client)
    resp = client.get("/api/voice/manifest", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body["tools"]) == _chat_tool_names()
    assert body["capabilities"]["wake_word"]["available"] is False
    assert body["engines"]["tts_engine"] == "fake-tts"
    assert body["engines"]["stt_engine"] == "fake-stt"
    # Direct ask stays the small read-only utility, said plainly.
    assert body["direct_ask_tools"] == ["web_search", "calculate_arithmetic"]


def test_voice_approval_ordinary_applies_once(tmp_path, monkeypatch):
    from backend.agent_runtime.approval import CHANNEL

    client = _api_client(tmp_path, monkeypatch)
    headers, _ = _auth(client)
    item = CHANNEL.defer("", "write_file", args={"path": "a.txt"},
                         owner_id=_user_id(client, headers))
    resp = client.post("/api/voice/approval-decision", headers=headers,
                       json={"approval_id": item.id, "transcript": "yes"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["applied"] is True
    assert CHANNEL.get(item.id).status == "approved"
    # Exactly once: a second spoken decision is a 409, not a flip.
    resp = client.post("/api/voice/approval-decision", headers=headers,
                       json={"approval_id": item.id, "transcript": "no"})
    assert resp.status_code == 409
    assert CHANNEL.get(item.id).status == "approved"


def test_voice_approval_sensitive_needs_on_screen_tap(tmp_path, monkeypatch):
    from backend.agent_runtime.approval import CHANNEL

    client = _api_client(tmp_path, monkeypatch)
    headers, _ = _auth(client)
    item = CHANNEL.defer("", "delete_note", args={"note_id": "n1"},
                         owner_id=_user_id(client, headers))
    resp = client.post("/api/voice/approval-decision", headers=headers,
                       json={"approval_id": item.id, "transcript": "yes"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["applied"] is False
    assert body["requires_on_screen"] is True
    assert CHANNEL.get(item.id).status == "pending"


def test_voice_approval_ambiguous_decides_nothing(tmp_path, monkeypatch):
    from backend.agent_runtime.approval import CHANNEL

    client = _api_client(tmp_path, monkeypatch)
    headers, _ = _auth(client)
    item = CHANNEL.defer("", "write_file", args={},
                         owner_id=_user_id(client, headers))
    resp = client.post("/api/voice/approval-decision", headers=headers,
                       json={"approval_id": item.id,
                             "transcript": "yes but wait"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["applied"] is False
    assert CHANNEL.get(item.id).status == "pending"


def test_voice_approval_other_account_is_not_found(tmp_path, monkeypatch):
    from backend.agent_runtime.approval import CHANNEL

    client = _api_client(tmp_path, monkeypatch)
    headers, _ = _auth(client)
    item = CHANNEL.defer("", "write_file", args={},
                         owner_id="someone-else")
    resp = client.post("/api/voice/approval-decision", headers=headers,
                       json={"approval_id": item.id, "transcript": "yes"})
    assert resp.status_code == 404
    assert CHANNEL.get(item.id).status == "pending"


def test_fake_stt_tts_roundtrip_still_works(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers, _ = _auth(client)
    resp = client.post("/api/voice/stt", headers=headers,
                       files={"file": ("a.webm", _WEBM, "audio/webm")})
    assert resp.json()["text"] == "make a note about the meeting"
    resp = client.post("/api/voice/tts", headers=headers,
                       json={"text": "Done — note saved."})
    assert resp.status_code == 200 and resp.content.startswith(b"RIFF")


# --- frontend wiring pins -------------------------------------------------

def _read(rel):
    return (_ROOT / "mainfiles" / "frontend" / rel).read_text(encoding="utf-8")


def test_frontend_voice_session_wiring():
    session = _read("js/features/voice/session.js")
    voice = _read("js/features/voice/voice.js")
    controller = _read("js/features/voice/controller.js")
    index = _read("index.html")
    strip = _read("js/features/approvals/strip.js")
    # Session entry + caption bar with live region + tap barge-in.
    assert 'id="voiceSessionBtn"' in index
    assert 'id="voiceCaption"' in index and 'aria-live="polite"' in index
    assert "data-voice-interrupt" in index and "bargeIn" in session
    # Spoken by default in session; standing setting rules outside.
    assert "isVoiceSessionActive()" in voice
    assert "noteVoiceReply(text)" in voice
    # Spoken turn auto-sends through the normal chat send in session.
    assert "window.__sangamVoiceSession" in controller
    # Speak-to-interrupt monitor + clean cancel.
    assert "startBargeMonitor" in session and "stopSpeaking()" in session
    # Dictation anywhere: caret insertion, secret fields excluded.
    assert "selectionStart" in controller
    assert "data-no-dictation" in controller
    assert "'password'" not in controller.split("dictateIntoFocused")[1][:600]
    # P51-B owner: mic always visible; tapping it is explicit
    # consent for browser voice typing when no local STT exists.
    # RK-C widened the lane to unknown-after-wait (!== true);
    # RL-B gates it on the Browser voice typing switch.
    assert "__sangamServerStt !== true" in controller
    assert "Browser voice typing is off" in controller
    assert "explicit consent" in controller and "'en-IN'" in controller
    assert "sangam:dictation-interim" in controller
    # Approval by voice: card button, endpoint, sensitive tap rule.
    assert "data-strip-voice" in strip
    assert "/voice/approval-decision" in strip
    assert "voice_sensitive" in strip
    assert "sangam:approval-pending" in strip
    assert "sangam:approval-pending" in session
    # No wake-word claim in the UI copy.
    assert "No wake word" in index
