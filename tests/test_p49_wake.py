"""P49-WAKE: sherpa-onnx detector core + honest gate + instant depth.

The detector was proven with the real engine/model in a scratch
venv (docs/planning/phase49/P49-WAKE.md); these tests run with
no engine installed and pin: readiness fails closed (available /
listening / can_enable all False even with consent and even if
engine+model were present), the detector wrapper feeds 16 kHz
mono only, retains no audio, resets on a hit, and refuses a
missing model; instant timer / listening-status / wake-status
grammar; no bundled engine/model/dependency; UI copy stays
disabled and honest. No network, no key, no microphone.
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

from backend.instant_commands import parse_instant_command  # noqa: E402
from backend.voice import wake as wake_mod  # noqa: E402
from backend.voice.session import session_capabilities  # noqa: E402
from backend.voice.wake import (  # noqa: E402
    MODEL_FILES,
    WakeDetector,
    can_enable,
    check_model_files,
    wake_readiness,
)

# --- readiness fails closed -------------------------------------------

def test_readiness_never_available_or_listening(tmp_path):
    for engine in (False, True):
        r = wake_readiness(model_dir=tmp_path,
                           engine_present=engine)
        assert r["available"] is False
        assert r["listening"] is False
        assert r["engine"]["bundled"] is False
        assert r["model"]["complete"] is False
        assert any("always-on microphone capture" in b
                   for b in r["blockers"])
        assert any("your laptop" in b for b in r["blockers"])
        assert "off by default" in r["consent_copy"]
        assert "never record or send" in r["consent_copy"]


def test_detector_ready_still_cannot_enable(tmp_path):
    for name in MODEL_FILES:
        (tmp_path / name).write_bytes(b"x")
    r = wake_readiness(model_dir=tmp_path, engine_present=True)
    assert r["detector_ready"] is True
    assert r["available"] is False and r["listening"] is False
    # Even with explicit consent: capture/measurement/decision
    # blockers keep the gate closed. Consent is also required.
    assert can_enable(True, r)["can_enable"] is False
    no_consent = can_enable(False, r)
    assert no_consent["can_enable"] is False
    assert any("consent" in x.lower()
               for x in no_consent["reasons"])


def test_model_file_check_and_constants():
    assert check_model_files(None)["configured"] is False
    assert wake_mod.PHRASE == "HEY SANGAM"
    assert wake_mod.PHRASE_TOKENS == "▁HE Y ▁SA NG A M"
    assert wake_mod.MODEL_ARCHIVE_BYTES == 17_626_723
    assert len(wake_mod.MODEL_ARCHIVE_SHA256) == 64
    # int8 runtime set is small; archive carries fp32 too.
    assert wake_mod.MODEL_RUNTIME_BYTES < 6_000_000
    assert wake_mod.ENGINE_EVALUATED_VERSION == "2.0.4"


def test_manifest_wake_readiness_honest():
    caps = session_capabilities()
    wake = caps["wake_word"]
    assert wake["available"] is False
    assert wake["listening"] is False
    assert wake["readiness"]["available"] is False
    assert caps["live_speech_to_speech"] is False  # SG-0676


# --- detector wrapper (fake spotter, no engine) ------------------------

class _FakeStream:
    def __init__(self):
        self.fed = []

    def accept_waveform(self, rate, samples):
        self.fed.append((rate, list(samples)))


class _FakeSpotter:
    """Hits once the fed samples contain a marker value."""

    def __init__(self):
        self.stream = _FakeStream()
        self.resets = 0
        self._ready = False
        self._hit = ""

    def create_stream(self):
        return self.stream

    def is_ready(self, stream):
        fed = stream.fed[-1][1] if stream.fed else []
        self._hit = "HEY SANGAM" if 0.99 in fed else ""
        ready, self._ready = bool(fed), False
        return ready and not getattr(self, "_done", False)

    def decode_stream(self, _stream):
        self._done = True

    def get_result(self, _stream):
        return self._hit

    def reset_stream(self, stream):
        self.resets += 1
        stream.fed.clear()
        self._done = False


def _model_dir(tmp_path):
    for name in MODEL_FILES:
        (tmp_path / name).write_bytes(b"x")
    return tmp_path


def test_detector_feed_hit_reset_and_no_retention(tmp_path):
    spotter = _FakeSpotter()
    seen = {}

    def factory(model_dir, keywords_file, threshold, score):
        seen["keywords"] = Path(keywords_file).read_text(
            encoding="utf-8")
        seen["threshold"] = threshold
        return spotter

    with WakeDetector(_model_dir(tmp_path),
                      spotter_factory=factory) as det:
        assert seen["keywords"].strip() == wake_mod.PHRASE_TOKENS
        assert seen["threshold"] == wake_mod.DEFAULT_THRESHOLD
        assert det.feed([0.0] * 1600) is None
        spotter._done = False
        assert det.feed([0.99] + [0.0] * 1599) == "HEY SANGAM"
        assert spotter.resets == 1
        # No audio retained on the detector object itself.
        for value in vars(det).values():
            assert not isinstance(value, (list, bytes, bytearray))
    with pytest.raises(RuntimeError):
        det.feed([0.0] * 160)


def test_detector_rejects_wrong_rate_missing_model_bad_threshold(
        tmp_path):
    with pytest.raises(FileNotFoundError):
        WakeDetector(tmp_path,
                     spotter_factory=lambda *_a: _FakeSpotter())
    with pytest.raises(ValueError):
        WakeDetector(_model_dir(tmp_path), threshold=1.5,
                     spotter_factory=lambda *_a: _FakeSpotter())
    with WakeDetector(_model_dir(tmp_path),
                      spotter_factory=lambda *_a: _FakeSpotter()
                      ) as det, pytest.raises(ValueError):
        det.feed([0.0] * 160, sample_rate=48000)


def test_wake_module_has_no_network_or_top_level_engine_import():
    text = (_ROOT / "mainfiles/backend/voice/wake.py").read_text(
        encoding="utf-8")
    for bad in ("httpx", "requests", "urllib", "socket",
                "sentencepiece", "pypinyin"):
        # Named only in prose explaining their absence is fine;
        # an import is not.
        assert f"import {bad}" not in text, bad
    for line in text.splitlines():
        if "import sherpa_onnx" in line:
            assert line.startswith("    "), line
    requirements = (_ROOT / "requirements.txt").read_text(
        encoding="utf-8").lower()
    assert "sherpa" not in requirements


# --- instant depth ------------------------------------------------------

@pytest.mark.parametrize("text,command", [
    ("are you listening?", "listening_status"),
    ("can you hear me", "listening_status"),
    ("mic status", "listening_status"),
    ("wake word status", "wake_word"),
    ("set a timer for 5 minutes", "reminder"),
    ("timer for 30 seconds", "reminder"),
    ("set timer for 1 hours", "reminder"),
])
def test_instant_depth_grammar(text, command):
    plan = parse_instant_command(text)
    assert plan is not None and plan["command"] == command, text


def test_timer_plan_exact_and_bounded():
    plan = parse_instant_command("set a timer for 5 minutes")
    assert plan["due"] == {"kind": "in_seconds", "seconds": 300}
    assert plan["title"] == "Timer"
    assert parse_instant_command(
        "set a timer for 9999 hours") is None
    assert parse_instant_command("set a timer") is None
    assert parse_instant_command(
        "are you listening to music") is None


def test_frontend_pins():
    instant = (_ROOT / "mainfiles/frontend/js/features/chat"
               "/instant_commands.js").read_text(encoding="utf-8")
    assert "are you listening" in instant
    assert "timer" in instant
    voice = (_ROOT / "mainfiles/frontend/js/features/voice"
             "/voice.js").read_text(encoding="utf-8")
    assert "data-voice-wakeword disabled" in voice
    assert "not always listening" in voice
    assert "proven in the lab" in voice
    assert "off by default" in voice
    assert "push-to-talk" in (_ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
