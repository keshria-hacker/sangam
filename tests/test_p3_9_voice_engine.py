"""P3-9: local speech engine adapter (VoiceStudio local-API shape).

A tiny stdlib HTTP server stands in for the separately-run local
engine (no real engine is installed here): it answers the contract
``voice_engine.py`` defines — GET /health, POST /tts (canned audio),
POST /stt (canned text), GET /voices — so the adapter is proven
end-to-end without a real engine. The negative is proven too: with
the stub down, detection reports unreachable and TTS/STT report
unavailable (VoiceError / HTTP 503), never a crash and never a fake
success.

Non-vacuity: the unavailable-path tests assert an ERROR is raised /
a 503 is returned. If the adapter ever pretended success (returned
canned audio or a canned transcript with no engine), those tests
fail — they cannot pass on a stubbed-out implementation.
"""

from __future__ import annotations

import base64
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

# P51B124-F: real-shaped webm (EBML header + Segment) — a heard
# recording is container-checked before the engine, so fake
# bytes no longer reach it.
_WEBM = (b"\x1aE\xdf\xa3\x8fB\x86\x81\x01B\x82\x84webm"
         b"B\x87\x81\x02\x18S\x80g" + b"\x00" * 32)

import backend.voice.service as svc  # noqa: E402
from backend import voice_engine as ve  # noqa: E402
from backend.voice import VoiceError, reset_voice_for_testing, voice_status  # noqa: E402
from backend.voice.engines import resolve_stt_engine, resolve_tts_engine  # noqa: E402

CANNED_WAV = b"RIFF\x24\x00\x00\x00WAVEfmt stub-audio-bytes"
CANNED_TEXT = "hello from stub"


class _StubHandler(BaseHTTPRequestHandler):
    """Minimal local-engine stand-in. ``mode`` selects the TTS shape."""

    mode = "bytes"  # "bytes" | "json"
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/health", "/"):
            self._send_json({"name": "stub-voice", "version": "0.1-test", "engine": "stub"})
        elif self.path == "/voices":
            self._send_json(
                {"voices": [{"id": "stub-voice-1", "name": "Stub Voice", "language": "en"}]}
            )
        else:
            self._send_json({"detail": "not found"}, status=404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        if self.path == "/tts":
            if self.mode == "json":
                self._send_json(
                    {"audio_base64": base64.b64encode(CANNED_WAV).decode(), "mime": "audio/wav"}
                )
            else:
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(CANNED_WAV)))
                self.end_headers()
                self.wfile.write(CANNED_WAV)
        elif self.path == "/stt":
            self._send_json({"text": CANNED_TEXT})
        else:
            self._send_json({"detail": "not found"}, status=404)


def _start_stub(mode: str = "bytes"):
    handler = type(f"_Stub{mode}", (_StubHandler,), {"mode": mode})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


@pytest.fixture()
def stub():
    server, url = _start_stub()
    yield url
    server.shutdown()
    server.server_close()


@pytest.fixture()
def stub_down():
    server, url = _start_stub()
    server.shutdown()
    server.server_close()
    return url


@pytest.fixture(autouse=True)
def _reset_voice():
    reset_voice_for_testing()
    yield
    reset_voice_for_testing()


# --- detection ---------------------------------------------------------------


def test_detect_reachable_reports_name_and_version(stub):
    result = ve.detect_engine(stub)
    assert result["reachable"] is True
    assert result["name"] == "stub-voice"
    assert result["version"] == "0.1-test"
    assert result["base_url"] == stub


def test_detect_unreachable_when_stub_down(stub_down):
    result = ve.detect_engine(stub_down)
    assert result["reachable"] is False
    assert result["name"] is None
    assert result["version"] is None
    assert "unreachable" in result["detail"]


def test_detect_unconfigured_returns_not_reachable():
    result = ve.detect_engine(None)
    assert result == {
        "base_url": None,
        "reachable": False,
        "name": None,
        "version": None,
        "detail": "No local speech engine configured.",
    }


def test_is_local_url_guard():
    assert ve.is_local_url("http://127.0.0.1:8000") is True
    assert ve.is_local_url("http://localhost:8000") is True
    assert ve.is_local_url("http://192.168.1.10:8000") is True
    assert ve.is_local_url("http://10.0.0.5:8000") is True
    assert ve.is_local_url("https://example.com") is False
    assert ve.is_local_url("https://8.8.8.8:8000") is False
    assert ve.is_local_url("localhost:8000") is False  # no scheme: not guessed
    assert ve.is_local_url(None) is False
    assert ve.normalize_base_url("  http://127.0.0.1:8000/ ") == "http://127.0.0.1:8000"


# --- adapter contract ----------------------------------------------------------


def test_tts_returns_canned_audio_bytes(stub):
    engine = ve.LocalSpeechEngine(stub)
    assert engine.is_available() is True
    audio, mime = engine.synthesize("hello")
    assert audio == CANNED_WAV
    assert mime == "audio/wav"


def test_tts_accepts_json_base64_audio():
    server, url = _start_stub(mode="json")
    try:
        audio, mime = ve.LocalSpeechEngine(url).synthesize("hello")
        assert audio == CANNED_WAV
        assert mime == "audio/wav"
    finally:
        server.shutdown()
        server.server_close()


def test_stt_returns_canned_text(stub):
    engine = ve.LocalSpeechEngine(stub)
    assert engine.transcribe(b"fake-audio", "a.webm") == CANNED_TEXT
    text, language = engine.transcribe_with_language(b"fake-audio", "a.webm")
    assert text == CANNED_TEXT
    assert language is None


def test_list_voices_from_stub(stub):
    voices = ve.LocalSpeechEngine(stub).list_voices()
    assert [v.id for v in voices] == ["stub-voice-1"]
    assert voices[0].engine == "local-speech"


def test_local_engine_unavailable_without_base_url(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "VOICE_LOCAL_ENGINE_URL", None)
    engine = ve.LocalSpeechEngine(None)
    assert engine.is_available() is False
    assert engine.status()["reachable"] is False
    with pytest.raises(RuntimeError, match="No local speech engine configured"):
        engine.synthesize("hello")
    with pytest.raises(RuntimeError, match="No local speech engine configured"):
        engine.transcribe(b"audio")


def test_synthesize_raises_when_engine_down(stub_down):
    # Non-vacuity: if the adapter faked success here, pytest.raises
    # fails — this test can only pass when the down engine errors.
    engine = ve.LocalSpeechEngine(stub_down)
    assert engine.is_available() is False
    with pytest.raises(RuntimeError, match="unreachable"):
        engine.synthesize("hello")
    with pytest.raises(RuntimeError, match="unreachable"):
        engine.transcribe(b"audio")


def test_resolve_local_engine_returns_none_without_config(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "VOICE_LOCAL_ENGINE_URL", None)
    assert ve.resolve_local_engine() is None


# --- service wiring ------------------------------------------------------------


def _env_engine(monkeypatch, url):
    from backend.config import settings

    monkeypatch.setattr(settings, "VOICE_LOCAL_ENGINE_URL", url)
    monkeypatch.setattr(settings, "VOICE_TTS_ENGINE", "auto")
    monkeypatch.setattr(settings, "VOICE_STT_ENGINE", "auto")


def test_service_synthesizes_via_local_engine(monkeypatch, stub):
    _env_engine(monkeypatch, stub)
    audio, mime = svc.synthesize("Hello **there**!")
    assert audio == CANNED_WAV
    assert mime == "audio/wav"
    assert svc.transcribe(b"bytes", "a.webm") == CANNED_TEXT


def test_service_auto_prefers_local_engine_when_configured(monkeypatch, stub):
    _env_engine(monkeypatch, stub)
    assert resolve_tts_engine("auto") is not None
    assert resolve_tts_engine("auto").name == "local-speech"
    assert resolve_stt_engine("auto") is not None
    assert resolve_stt_engine("auto").name == "local-speech"


def test_service_unavailable_path_is_honest(monkeypatch, stub_down):
    # No engine configured at all: honest "no engine" error.
    _env_engine(monkeypatch, None)
    with pytest.raises(VoiceError, match="Speaking is not set up"):
        svc.synthesize("hello")
    with pytest.raises(VoiceError, match="Listening is not set up"):
        svc.transcribe(b"bytes")
    # Engine configured but down: honest "unreachable" error — and
    # non-vacuous: a fake success would return audio instead of raising.
    _env_engine(monkeypatch, stub_down)
    with pytest.raises(VoiceError, match="not reachable"):
        svc.synthesize("hello")
    with pytest.raises(VoiceError, match="not reachable"):
        svc.transcribe(b"bytes")


def test_service_local_override_does_not_leak(monkeypatch, stub):
    from backend.config import settings

    monkeypatch.setattr(settings, "VOICE_TTS_ENGINE", "none")
    monkeypatch.setattr(settings, "VOICE_STT_ENGINE", "none")
    monkeypatch.setattr(settings, "VOICE_LOCAL_ENGINE_URL", None)
    token = ve.set_request_base_url(stub)
    try:
        audio, _mime = svc.synthesize("hello")
        assert audio == CANNED_WAV
    finally:
        ve.reset_request_base_url(token)
    # Override cleared + no env engine: the next call must NOT reuse
    # the previous request's engine.
    reset_voice_for_testing()
    with pytest.raises(VoiceError, match="Speaking is not set up"):
        svc.synthesize("hello")


def test_voice_status_lists_local_engine(monkeypatch, stub):
    _env_engine(monkeypatch, stub)
    status = voice_status()
    local = [e for e in status["engines"] if e["name"] == "local-speech"]
    assert len(local) == 1
    assert local[0]["available"] is True
    assert status["tts_engine"] == "local-speech"


# --- API -----------------------------------------------------------------------


def _api_client(tmp_path, monkeypatch, voice_on: bool = True):
    import backend.voice.service as svc_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "FEATURE_VOICE", voice_on)
    monkeypatch.setattr(settings, "VOICE_TTS_ENGINE", "auto")
    monkeypatch.setattr(settings, "VOICE_STT_ENGINE", "auto")
    monkeypatch.setattr(settings, "VOICE_LOCAL_ENGINE_URL", None)
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/p39.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    svc_mod.reset_voice_for_testing()
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p39_test_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = (
        resp.json()
        if resp.status_code == 201
        else client.post("/api/auth/login", json=creds).json()
    )
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def test_api_engine_status_unconfigured(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.get("/api/voice/engine", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["configured"] is False
    assert body["reachable"] is False
    assert body["base_url"] is None
    # The status endpoint also carries the local engine honestly.
    status = client.get("/api/voice/status", headers=headers).json()
    local = [e for e in status["engines"] if e["name"] == "local-speech"]
    assert len(local) == 1 and local[0]["available"] is False


def test_api_engine_status_requires_auth(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    assert client.get("/api/voice/engine").status_code == 401


def test_api_engine_test_reachable_unreachable_and_guarded(tmp_path, monkeypatch, stub, stub_down):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/engine/test", json={"base_url": stub}, headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["reachable"] is True
    assert body["name"] == "stub-voice"
    assert body["version"] == "0.1-test"
    resp = client.post("/api/voice/engine/test", json={"base_url": stub_down}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["reachable"] is False
    # Public hosts are refused, not probed.
    resp = client.post(
        "/api/voice/engine/test", json={"base_url": "https://example.com"}, headers=headers
    )
    assert resp.status_code == 422
    resp = client.post("/api/voice/engine/test", json={"base_url": "not-a-url"}, headers=headers)
    assert resp.status_code == 422


def test_api_settings_roundtrip_base_url(tmp_path, monkeypatch, stub):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    cur = client.get("/api/user/settings", headers=headers).json()["settings"]
    resp = client.put(
        "/api/user/settings",
        json={"settings": {**cur, "voiceEngineBaseUrl": stub}},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    loaded = client.get("/api/user/settings", headers=headers).json()["settings"]
    assert loaded["voiceEngineBaseUrl"] == stub
    # Engine status now reads the per-account URL and probes it live.
    body = client.get("/api/voice/engine", headers=headers).json()
    assert body["configured"] is True
    assert body["source"] == "settings"
    assert body["reachable"] is True
    assert body["name"] == "stub-voice"


def test_api_tts_stt_through_per_account_engine(tmp_path, monkeypatch, stub):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    cur = client.get("/api/user/settings", headers=headers).json()["settings"]
    assert (
        client.put(
            "/api/user/settings",
            json={"settings": {**cur, "voiceEngineBaseUrl": stub}},
            headers=headers,
        ).status_code
        == 200
    )
    resp = client.post("/api/voice/tts", json={"text": "hello"}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "audio/wav"
    assert resp.content == CANNED_WAV
    resp = client.post(
        "/api/voice/stt", files={"file": ("a.webm", _WEBM, "audio/webm")}, headers=headers
    )
    assert resp.status_code == 200
    assert resp.json() == {"text": CANNED_TEXT}


def test_api_tts_stt_unavailable_without_engine(tmp_path, monkeypatch):
    # Non-vacuity: 503 (honest unavailable), not a 200 with faked audio.
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/tts", json={"text": "hi"}, headers=headers)
    assert resp.status_code == 503
    assert "Speaking is not set up" in resp.json()["detail"]
    resp = client.post(
        "/api/voice/stt", files={"file": ("a.webm", _WEBM, "audio/webm")}, headers=headers
    )
    assert resp.status_code == 503
    assert "Listening is not set up" in resp.json()["detail"]


def test_api_tts_unavailable_when_configured_engine_down(tmp_path, monkeypatch, stub_down):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    cur = client.get("/api/user/settings", headers=headers).json()["settings"]
    assert (
        client.put(
            "/api/user/settings",
            json={"settings": {**cur, "voiceEngineBaseUrl": stub_down}},
            headers=headers,
        ).status_code
        == 200
    )
    # Engine status reports the down engine honestly…
    body = client.get("/api/voice/engine", headers=headers).json()
    assert body["reachable"] is False
    # …and TTS/STT fail honestly instead of faking success.
    resp = client.post("/api/voice/tts", json={"text": "hi"}, headers=headers)
    assert resp.status_code == 503
    assert "not reachable" in resp.json()["detail"]
    resp = client.post(
        "/api/voice/stt", files={"file": ("a.webm", _WEBM, "audio/webm")}, headers=headers
    )
    assert resp.status_code == 503
    assert "not reachable" in resp.json()["detail"]
