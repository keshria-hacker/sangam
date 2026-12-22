"""Voice cluster batch tests (SG-0678/SG-0683/SG-0684/SG-0685, D-VOICE2-1–4):
deterministic VAD, recording/meeting summarization, audio-language
detection, voice -> tool -> spoken answer. Real-time two-way (SG-0676)
is BLOCKED on a live real-time voice engine and has no test here by
design — nothing about it is locally closable.
"""
from __future__ import annotations

import base64
import io
import math
import os
import struct
import wave
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.voice import reset_voice_for_testing  # noqa: E402
from backend.voice.langdetect import detect_language  # noqa: E402
from backend.voice.vad import detect_voice_activity  # noqa: E402

# P51B124-F: real-shaped webm (EBML header + Segment) — a heard
# recording is container-checked before the engine, so fake
# bytes no longer reach it.
_WEBM = (b"\x1aE\xdf\xa3\x8fB\x86\x81\x01B\x82\x84webm"
         b"B\x87\x81\x02\x18S\x80g" + b"\x00" * 32)


@pytest.fixture(autouse=True)
def _reset_voice():
    reset_voice_for_testing()
    yield
    reset_voice_for_testing()


# --- synthetic WAV fixtures (stdlib wave only) -------------------------------

def _make_wav(parts: list[tuple[str, float]], rate: int = 8000) -> bytes:
    """Build a mono 16-bit WAV: parts are ("tone"|"silence", seconds)."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        frames = bytearray()
        for kind, dur in parts:
            n = int(rate * dur)
            if kind == "tone":
                for i in range(n):
                    frames += struct.pack(
                        "<h", int(0.4 * 32767 * math.sin(2 * math.pi * 440 * i / rate)))
            else:
                frames += b"\x00\x00" * n
        wav.writeframes(bytes(frames))
    return buf.getvalue()


# --- SG-0678: VAD ------------------------------------------------------------

def test_vad_single_burst_segment():
    result = detect_voice_activity(
        _make_wav([("silence", 0.5), ("tone", 1.0), ("silence", 0.5)]))
    assert len(result["segments"]) == 1
    seg = result["segments"][0]
    assert abs(seg["start"] - 0.5) <= 0.04
    assert abs(seg["end"] - 1.5) <= 0.04
    assert result["duration_s"] == 2.0
    assert result["speech_ratio"] == 0.5


def test_vad_pure_silence_has_no_segments():
    result = detect_voice_activity(_make_wav([("silence", 1.0)]))
    assert result["segments"] == []
    assert result["speech_s"] == 0.0


def test_vad_continuous_speech_still_found():
    # No quiet stretch to learn a floor from: the peak cap must keep
    # the whole clip detected instead of thresholding it away.
    result = detect_voice_activity(_make_wav([("tone", 1.0)]))
    assert len(result["segments"]) == 1
    assert result["segments"][0]["start"] == 0.0
    assert result["speech_ratio"] == 1.0


def test_vad_two_bursts_are_two_segments():
    result = detect_voice_activity(_make_wav([
        ("silence", 0.3), ("tone", 0.5), ("silence", 0.6),
        ("tone", 0.5), ("silence", 0.3)]))
    assert len(result["segments"]) == 2
    assert abs(result["segments"][0]["start"] - 0.3) <= 0.04
    assert abs(result["segments"][1]["start"] - 1.4) <= 0.04


def test_vad_short_gap_is_merged_and_short_blip_dropped():
    merged = detect_voice_activity(
        _make_wav([("tone", 0.5), ("silence", 0.1), ("tone", 0.5)]))
    assert len(merged["segments"]) == 1
    assert abs(merged["segments"][0]["duration"] - 1.1) <= 0.04
    blip = detect_voice_activity(_make_wav([("tone", 0.05), ("silence", 0.5)]))
    assert blip["segments"] == []


def test_vad_rejects_non_wav():
    with pytest.raises(ValueError, match="Not a readable WAV"):
        detect_voice_activity(b"fake-audio-bytes")
    with pytest.raises(ValueError, match="Empty audio"):
        detect_voice_activity(b"")


# --- SG-0684: local language detector ----------------------------------------

_EN = ("The quick brown fox jumps over the lazy dog and the cat is in "
       "the house with the people who are there")
_FR = ("Le chat est dans la maison et le chien est avec les enfants qui "
       "sont dans le jardin pour le déjeuner")
_DE = ("Der Hund ist in dem Haus und die Katze ist mit den Kindern, die "
       "in dem Garten sind, und das ist gut")
_ES = ("El gato está en la casa y el perro está con los niños que están "
       "en el jardín para la cena de la familia")


def test_langdetect_english_french_german_spanish():
    assert detect_language(_EN)["language"] == "en"
    assert detect_language(_FR)["language"] == "fr"
    assert detect_language(_DE)["language"] == "de"
    assert detect_language(_ES)["language"] == "es"
    assert detect_language(_EN)["confidence"] >= 0.55


def test_langdetect_unknown_on_gibberish_and_short_text():
    assert detect_language("zxqv wjkl bntp qrxz")["language"] is None
    assert detect_language("hello world")["language"] is None
    assert detect_language("")["language"] is None


# --- API ---------------------------------------------------------------------

class _FakeTTS:
    name = "fake-tts"

    def is_available(self):
        return True

    def synthesize(self, _text, _voice_id=None):
        return b"RIFFfake-wav", "audio/wav"

    def list_voices(self):
        return []


class _FakeSTT:
    """Plain STT: transcript only, no language report."""

    name = "fake-stt"
    text = "hello world"

    def __init__(self, text: str = "hello world"):
        self.text = text

    def is_available(self):
        return True

    def transcribe(self, _audio, _filename="audio.webm"):
        return self.text


class _FakeSTTWithLanguage(_FakeSTT):
    """STT that also reports the language it detected (engine path)."""

    def __init__(self, text: str, language: str):
        super().__init__(text)
        self.language = language

    def transcribe_with_language(self, _audio, _filename="audio.webm"):
        return self.text, self.language


class _FakeExecutor:
    def __init__(self):
        self.calls = []

    async def execute(self, call):
        from backend.tools.schemas import ToolResult

        self.calls.append(call)
        return ToolResult(
            tool_call_id=call.id,
            name=call.name,
            content=str({"results": [
                {"title": "Sangam", "snippet": "An all-in-one AI workspace.",
                 "url": "https://example.test/sangam"}]}),
            data={"results": [
                {"title": "Sangam", "snippet": "An all-in-one AI workspace.",
                 "url": "https://example.test/sangam"}],
                "query": call.arguments.get("query")},
            is_error=False,
        )


def _api_client(tmp_path, monkeypatch, voice_on: bool = True):
    import backend.voice.service as svc_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "FEATURE_VOICE", voice_on)
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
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
    creds = {"username": "voice2_test_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _install_fake_engines(monkeypatch, stt):
    import backend.voice.service as svc_mod

    monkeypatch.setattr(svc_mod, "resolve_tts_engine", lambda _cfg: _FakeTTS())
    monkeypatch.setattr(svc_mod, "resolve_stt_engine", lambda _cfg: stt)


_SUMMARY_TRANSCRIPT = (
    "The quarterly review covered revenue growth. "
    "Revenue growth came from the new product line. "
    "The new product line launched in March. "
    "March sales exceeded the forecast. "
    "The forecast was raised for the next quarter. "
    "The next quarter will focus on retention."
)


def test_voice_vad_route_matches_unit_result(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    audio = _make_wav([("silence", 0.5), ("tone", 1.0), ("silence", 0.5)])
    resp = client.post("/api/voice/vad", files={"file": ("rec.wav", audio, "audio/wav")},
                       headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["segments"]) == 1
    assert abs(body["segments"][0]["start"] - 0.5) <= 0.04
    assert body["sample_rate"] == 8000


def test_voice_vad_route_rejects_non_wav(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/vad", files={"file": ("a.webm", b"fake", "audio/webm")},
                       headers=headers)
    assert resp.status_code == 422


def test_voice_summarize_audio_uses_staged_transcript(tmp_path, monkeypatch):
    _install_fake_engines(monkeypatch, _FakeSTT(_SUMMARY_TRANSCRIPT))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/summarize",
                       files={"file": ("rec.wav", _make_wav([("tone", 0.2)]), "audio/wav")},
                       headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["transcript"] == _SUMMARY_TRANSCRIPT
    # Extractive: every summary sentence comes verbatim from the transcript.
    assert body["sentences"]
    for sentence in body["sentences"]:
        assert sentence in _SUMMARY_TRANSCRIPT
    assert body["summary"]
    assert body["source_sentences"] == 6


def test_voice_summarize_text_matches_summarizer_directly(tmp_path, monkeypatch):
    from backend.document_capability import summarize

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/summarize-text",
                       json={"transcript": _SUMMARY_TRANSCRIPT, "style": "short"},
                       headers=headers)
    assert resp.status_code == 200
    assert resp.json()["summary"] == summarize(_SUMMARY_TRANSCRIPT, "short")["summary"]
    resp = client.post("/api/voice/summarize-text",
                       json={"transcript": _SUMMARY_TRANSCRIPT, "style": "nope"},
                       headers=headers)
    assert resp.status_code == 422


def test_voice_summarize_no_engine_is_503(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/summarize",
                       files={"file": ("rec.wav", _make_wav([("tone", 0.2)]), "audio/wav")},
                       headers=headers)
    assert resp.status_code == 503


def test_voice_detect_language_engine_path_wins(tmp_path, monkeypatch):
    _install_fake_engines(monkeypatch, _FakeSTTWithLanguage(_FR, "fr"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/detect-language",
                       files={"file": ("a.webm", _WEBM, "audio/webm")},
                       headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["language"] == "fr"
    assert body["source"] == "engine"
    assert body["confidence"] == 1.0


def test_voice_detect_language_local_path_over_transcript(tmp_path, monkeypatch):
    _install_fake_engines(monkeypatch, _FakeSTT(_DE))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/detect-language",
                       files={"file": ("a.webm", _WEBM, "audio/webm")},
                       headers=headers)
    assert resp.status_code == 200
    assert resp.json()["language"] == "de"
    assert resp.json()["source"] == "local"


def test_voice_detect_language_never_from_filename(tmp_path, monkeypatch):
    # French transcript in a file named audio-en.wav: the answer must
    # come from the transcript content, never from file metadata.
    _install_fake_engines(monkeypatch, _FakeSTT(_FR))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/detect-language",
                       files={"file": ("audio-en.wav", _make_wav([("tone", 0.2)]), "audio/wav")},
                       headers=headers)
    assert resp.status_code == 200
    assert resp.json()["language"] == "fr"


def test_voice_detect_language_unknown_on_gibberish(tmp_path, monkeypatch):
    _install_fake_engines(monkeypatch, _FakeSTT("zxqv wjkl bntp qrxz"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/detect-language",
                       files={"file": ("a.webm", _WEBM, "audio/webm")},
                       headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["language"] is None
    assert body["source"] == "unknown"


def test_voice_ask_web_search_spoken_back(tmp_path, monkeypatch):
    import backend.api_routes.voice_routes as vr

    _install_fake_engines(monkeypatch, _FakeSTT("what is Sangam"))
    fake_executor = _FakeExecutor()
    monkeypatch.setattr(vr, "executor", fake_executor)
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/ask",
                       files={"file": ("a.webm", _WEBM, "audio/webm")},
                       data={"tool": "web_search"},
                       headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["transcript"] == "what is Sangam"
    # The transcript becomes the web_search query, through the executor.
    assert len(fake_executor.calls) == 1
    assert fake_executor.calls[0].name == "web_search"
    assert fake_executor.calls[0].arguments["query"] == "what is Sangam"
    assert "Sangam" in body["answer_text"]
    assert "all-in-one AI workspace" in body["answer_text"]
    assert body["audio_mime"] == "audio/wav"
    assert base64.b64decode(body["audio_base64"]).startswith(b"RIFF")


def test_voice_ask_real_executor_calculator(tmp_path, monkeypatch):
    # Same route, but the REAL shared ToolExecutor + the real
    # calculate_arithmetic tool: transcript "12 * 8" -> exact result 96.
    _install_fake_engines(monkeypatch, _FakeSTT("12 * 8"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/ask",
                       files={"file": ("a.webm", _WEBM, "audio/webm")},
                       data={"tool": "calculate_arithmetic"},
                       headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["transcript"] == "12 * 8"
    assert body["tool_result"]["exact_result"] == "96"
    assert body["answer_text"] == "The answer is 96."
    assert base64.b64decode(body["audio_base64"]).startswith(b"RIFF")


def test_voice_ask_speak_false_returns_text_only(tmp_path, monkeypatch):
    import backend.api_routes.voice_routes as vr

    _install_fake_engines(monkeypatch, _FakeSTT("what is Sangam"))
    monkeypatch.setattr(vr, "executor", _FakeExecutor())
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/ask",
                       files={"file": ("a.webm", _WEBM, "audio/webm")},
                       data={"tool": "web_search", "speak": "false"},
                       headers=headers)
    assert resp.status_code == 200
    assert resp.json()["audio_base64"] is None
    assert resp.json()["audio_mime"] is None
    assert "Sangam" in resp.json()["answer_text"]


def test_voice_ask_rejects_unallowlisted_tool(tmp_path, monkeypatch):
    import backend.api_routes.voice_routes as vr

    _install_fake_engines(monkeypatch, _FakeSTT("read the file"))
    fake_executor = _FakeExecutor()
    monkeypatch.setattr(vr, "executor", fake_executor)
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/ask",
                       files={"file": ("a.webm", _WEBM, "audio/webm")},
                       data={"tool": "write_file"},
                       headers=headers)
    assert resp.status_code == 422
    assert fake_executor.calls == []


def test_voice_ask_no_engine_is_503(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/voice/ask",
                       files={"file": ("a.webm", _WEBM, "audio/webm")},
                       data={"tool": "web_search"},
                       headers=headers)
    assert resp.status_code == 503
