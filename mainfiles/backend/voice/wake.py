"""backend.voice.wake — P49-WAKE: sherpa-onnx wake detector core.

Measured in a scratch venv on 2026-12-17 (detail:
docs/planning/phase49/P49-WAKE.md): sherpa-onnx 2.0.4 +
sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01 (int8)
detects its test keywords on the model's own test audio at
RTF ~0.03 on one thread in the build VM, with zero false
accepts for "hey sangam" on looped negative speech / silence /
noise / tone. That proves the *detector*. It does not prove a
product wake word: Sangam has no always-on microphone capture
(the mic lives in a browser tab, only while dictating), no
human "hey Sangam" detection rate has been measured on the
owner's laptop, and the owner has not yet decided on an
always-on microphone. So ``available`` stays False, the
settings switch stays disabled, and nothing here listens.

What this module is: the real, tested detector adapter the
future desktop/helper capture layer will feed — optional
engine (never a core dependency, never bundled), model files
supplied on this computer only (no download in this batch),
fixed phrase with precomputed BPE tokens (no sentencepiece /
pypinyin at runtime), in-process only: audio is fed in, a
keyword event comes out, no audio is stored or sent anywhere.
"""
from __future__ import annotations

import importlib.util
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

# Evaluated pin (scratch venv, 2026-12-17). Not in
# requirements.txt: ~17 MB of wheels / ~49 MB installed is too
# much to force on every user for a default-off feature; the
# optional-engine pattern (kokoro / faster-whisper) applies.
ENGINE_PACKAGE = "sherpa-onnx"
ENGINE_EVALUATED_VERSION = "2.0.4"
ENGINE_LICENCE = "Apache-2.0"

MODEL_NAME = "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01"
# Model README in the release archive states Apache License 2.0.
# Caveat recorded in P49-WAKE.md: the GigaSpeech training audio
# itself is non-commercial-research terms; the dataset card says
# a trained model's licence is independent, but Sangam records
# the caveat rather than claiming legal clearance.
MODEL_LICENCE = "Apache-2.0 (stated in model README)"
MODEL_ARCHIVE_BYTES = 17_626_723
MODEL_ARCHIVE_SHA256 = (
    "f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a")

# int8 runtime set actually needed (~5.5 MB); the archive also
# carries fp32 files Sangam would not ship/use.
MODEL_FILES = {
    "encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx": 4_807_159,
    "decoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx": 277_985,
    "joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx": 163_380,
    "tokens.txt": 5_006,
    "bpe.model": 244_837,
}
MODEL_RUNTIME_BYTES = sum(MODEL_FILES.values())

PHRASE = "HEY SANGAM"
# Precomputed with the model's own bpe.model (validated: the
# same method reproduces the archive's test_keywords.txt lines
# exactly). Runtime therefore needs no sentencepiece/pypinyin,
# which sherpa-onnx's text2token helper would otherwise pull in.
PHRASE_TOKENS = "▁HE Y ▁SA NG A M"
SAMPLE_RATE = 16000
DEFAULT_THRESHOLD = 0.25  # upstream default; 0.1 also clean in lab
DEFAULT_SCORE = 1.0

MODEL_DIR_ENV = "SANGAM_WAKE_MODEL_DIR"

# The blockers that keep the product switch off even when the
# detector itself is present. Order = what the owner hears.
CAPTURE_BLOCKER = (
    "Sangam has no always-on microphone capture yet: the "
    "microphone lives in the browser tab and is only on while "
    "you dictate. A wake word needs the desktop app or a "
    "native helper with a visible mic-live indicator and "
    "one-tap mute, so the tab-closed case is honest too.")
MEASUREMENT_BLOCKER = (
    "No human 'hey Sangam' detection rate or false-wake rate "
    "has been measured on your laptop, in your room, with "
    "your voice and microphone. Lab numbers on sample audio "
    "are not that measurement.")
OWNER_DECISION_BLOCKER = (
    "An always-on microphone is your decision to make first: "
    "it stays off by default, audio would be checked on this "
    "computer only and never recorded or sent before the "
    "phrase, and sensitive actions would still need a tap.")


def _engine_present() -> bool:
    return importlib.util.find_spec("sherpa_onnx") is not None


def model_dir_from_env() -> Path | None:
    raw = os.environ.get(MODEL_DIR_ENV, "").strip()
    return Path(raw) if raw else None


def check_model_files(model_dir: Path | None) -> dict[str, Any]:
    """Which required int8 files are present (name + size only)."""
    if model_dir is None:
        return {"configured": False, "present": [],
                "missing": sorted(MODEL_FILES), "complete": False}
    present, missing = [], []
    for name in sorted(MODEL_FILES):
        path = model_dir / name
        if path.is_file() and path.stat().st_size > 0:
            present.append(name)
        else:
            missing.append(name)
    return {"configured": True, "present": present,
            "missing": missing, "complete": not missing}


def wake_readiness(model_dir: Path | None = None,
                   engine_present: bool | None = None) -> dict[str, Any]:
    """Honest readiness: detector pieces vs product availability.

    ``available`` is False until capture, measurement and the
    owner's always-on decision all land — even if the engine
    and model happen to be installed on this computer.
    """
    if model_dir is None:
        model_dir = model_dir_from_env()
    if engine_present is None:
        engine_present = _engine_present()
    files = check_model_files(model_dir)
    detector_ready = bool(engine_present and files["complete"])
    blockers = []
    if not engine_present:
        blockers.append(
            f"The optional {ENGINE_PACKAGE} engine is not "
            "installed on this computer (it is not bundled).")
    if not files["complete"]:
        blockers.append(
            "The wake model files are not on this computer "
            f"({MODEL_NAME}, about "
            f"{MODEL_RUNTIME_BYTES / 1_000_000:.1f} MB for the "
            "small int8 set; Sangam does not download them "
            "without your consent).")
    blockers += [CAPTURE_BLOCKER, MEASUREMENT_BLOCKER,
                 OWNER_DECISION_BLOCKER]
    return {
        "available": False,
        "listening": False,
        "phrase": PHRASE.title(),
        "detector_ready": detector_ready,
        "engine": {"package": ENGINE_PACKAGE,
                   "evaluated_version": ENGINE_EVALUATED_VERSION,
                   "licence": ENGINE_LICENCE,
                   "installed": bool(engine_present),
                   "bundled": False},
        "model": {"name": MODEL_NAME, "licence": MODEL_LICENCE,
                  "runtime_bytes": MODEL_RUNTIME_BYTES,
                  "archive_bytes": MODEL_ARCHIVE_BYTES,
                  "archive_sha256": MODEL_ARCHIVE_SHA256,
                  **files},
        "blockers": blockers,
        "consent_copy": (
            "If wake word is ever turned on, Sangam would keep "
            "the microphone on, check audio on this computer "
            "only for 'hey Sangam', never record or send audio "
            "before the phrase, show a mic-live indicator that "
            "cannot be hidden, and stop capture the moment you "
            "mute. It is off by default, and this switch "
            "cannot turn it on yet."),
        "measured_lab": (
            "Detector proven in the lab on sample audio "
            "(2026-12-17): test keywords detected, zero false "
            "'hey Sangam' accepts on looped negative speech, "
            "silence, noise and tone, about 3% of one CPU core "
            "in the build VM. Not measured on your laptop."),
    }


def can_enable(consent: bool,
               readiness: dict[str, Any] | None = None) -> dict[str, Any]:
    """Gate for any future enable path. Fails closed today."""
    readiness = readiness or wake_readiness()
    reasons = []
    if not consent:
        reasons.append("Explicit owner consent is required; "
                       "wake word is never default-on.")
    reasons += readiness["blockers"]
    return {"can_enable": False, "reasons": reasons}


def _real_spotter_factory(model_dir: Path, keywords_file: str,
                          threshold: float, score: float) -> Any:
    import sherpa_onnx  # noqa: PLC0415 — optional engine, lazy

    stem = "epoch-12-avg-2-chunk-16-left-64.int8.onnx"
    return sherpa_onnx.KeywordSpotter(
        tokens=str(model_dir / "tokens.txt"),
        encoder=str(model_dir / f"encoder-{stem}"),
        decoder=str(model_dir / f"decoder-{stem}"),
        joiner=str(model_dir / f"joiner-{stem}"),
        keywords_file=keywords_file,
        num_threads=1,
        sample_rate=SAMPLE_RATE,
        keywords_threshold=threshold,
        keywords_score=score)


class WakeDetector:
    """Feed 16 kHz mono float samples; get a keyword or None.

    No audio is retained: samples go straight to the spotter
    stream and are never stored on this object, written to
    disk, or sent anywhere. ``spotter_factory`` is injectable
    so tests run with no engine installed.
    """

    def __init__(self, model_dir: Path,
                 threshold: float = DEFAULT_THRESHOLD,
                 score: float = DEFAULT_SCORE,
                 spotter_factory: Callable[..., Any] | None = None):
        files = check_model_files(model_dir)
        if not files["complete"]:
            raise FileNotFoundError(
                "Wake model files missing: "
                + ", ".join(files["missing"]))
        if not 0.0 < threshold < 1.0:
            raise ValueError("threshold must be between 0 and 1")
        self._tmp = tempfile.TemporaryDirectory(
            prefix="sangam-wake-")
        keywords = Path(self._tmp.name) / "keywords.txt"
        keywords.write_text(PHRASE_TOKENS + "\n", encoding="utf-8")
        factory = spotter_factory or _real_spotter_factory
        self._spotter = factory(model_dir, str(keywords),
                                threshold, score)
        self._stream = self._spotter.create_stream()
        self._closed = False

    def feed(self, samples, sample_rate: int = SAMPLE_RATE) -> str | None:
        if self._closed:
            raise RuntimeError("WakeDetector is closed")
        if sample_rate != SAMPLE_RATE:
            raise ValueError(
                f"Wake detector needs {SAMPLE_RATE} Hz mono "
                f"audio, got {sample_rate} Hz; resample in the "
                "capture layer, never guess here.")
        self._stream.accept_waveform(sample_rate, list(samples))
        while self._spotter.is_ready(self._stream):
            self._spotter.decode_stream(self._stream)
            result = self._spotter.get_result(self._stream)
            if result:
                self._spotter.reset_stream(self._stream)
                return str(result)
        return None

    def close(self) -> None:
        self._closed = True
        self._stream = None
        self._spotter = None
        self._tmp.cleanup()

    def __enter__(self) -> WakeDetector:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
