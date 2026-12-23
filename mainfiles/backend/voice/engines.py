"""
voice/engines.py — pluggable TTS/STT engines.

Everything here is optional and lazy: missing pip packages or unreachable
servers make an engine report unavailable instead of raising at import.
Sangam never requires voice dependencies to run.

Engines:
- kokoro          local neural TTS (pip `kokoro`, ~30MB, 2x realtime on CPU)
- faster-whisper  local STT (pip `faster-whisper`, offline)
- openai          any OpenAI-compatible audio server:
                  OpenAI, a local the voice studio backend (/v1/audio/*),
                  speaches, etc.
"""
from __future__ import annotations

import io
import json
import logging
import math
import re
import threading
import time
import wave
from dataclasses import dataclass
from typing import Protocol

from backend.voice_engine import configured_base_url, resolve_local_engine

logger = logging.getLogger(__name__)

# P31-PERF bounds. A TTS response / synthesised wav is held whole in
# memory by design (the API returns bytes), so cap it plainly instead
# of letting a broken or hostile engine server OOM the process.
# 64 MiB of 24 kHz 16-bit mono wav is ~23 minutes of speech — far
# past the per-request text cap.
MAX_AUDIO_BYTES = 64 * 1024 * 1024
# A failed local-model load is retried at most this often: status
# probes (describe_engines builds a fresh engine object per call)
# must not re-attempt a multi-second import/init every poll, but a
# user who installs the package mid-run still recovers without a
# restart within the throttle window.
_LOAD_RETRY_S = 30.0


def _safe_audio_suffix(filename: str) -> str:
    """Temp-file suffix from a caller-supplied filename, Windows-safe.

    P31-PERF: the suffix used to be everything after the last dot,
    so ``x.webm/../../evil`` or a 500-char extension reached
    NamedTemporaryFile verbatim (path separators / invalid Windows
    characters). Only a short alphanumeric extension survives."""
    ext = filename.rsplit(".", 1)[-1] if "." in (filename or "") else ""
    if re.fullmatch(r"[A-Za-z0-9]{1,10}", ext or ""):
        return "." + ext.lower()
    return ".webm"


def _safe_upload_name(filename: str) -> str:
    """Multipart filename with no path separators or quotes."""
    name = re.sub(r"[^A-Za-z0-9._-]", "_", (filename or "").strip())
    return name[-100:] or "audio.webm"


def _read_capped(resp, cap: int | None = None) -> bytes:
    """Stream an httpx response body up to ``cap`` bytes, plainly
    refusing anything larger instead of buffering it whole."""
    if cap is None:
        cap = MAX_AUDIO_BYTES
    chunks: list[bytes] = []
    total = 0
    for chunk in resp.iter_bytes():
        total += len(chunk)
        if total > cap:
            raise RuntimeError(
                f"voice engine response too large (over {cap} bytes)")
        chunks.append(chunk)
    return b"".join(chunks)


@dataclass
class VoiceInfo:
    id: str
    name: str
    engine: str
    language: str = "en"


@dataclass
class EngineStatus:
    name: str
    kind: str  # "tts" | "stt"
    available: bool
    detail: str = ""


class TTSEngine(Protocol):
    name: str

    def is_available(self) -> bool: ...
    def synthesize(self, text: str, voice_id: str | None = None) -> tuple[bytes, str]:
        """Return (wav_bytes, mime_type). May raise on failure."""
        ...
    def list_voices(self) -> list[VoiceInfo]: ...


class STTEngine(Protocol):
    name: str

    def is_available(self) -> bool: ...
    def transcribe(self, audio: bytes, filename: str = "audio.webm") -> str:
        """Return transcript text. May raise on failure."""
        ...


# --- kokoro (local TTS) --------------------------------------------------------

class KokoroTTSEngine:
    """Local neural TTS. First use downloads the model (~300MB) via HF."""

    name = "kokoro"
    # P31-PERF: class-level cache. describe_engines()/resolve build a
    # fresh engine object per call, and the old instance-attribute
    # assignment meant every status probe re-initialised the pipeline
    # (and every failure was retried unthrottled).
    _pipeline: object = None
    _load_error: str = ""
    _load_failed_at: float = 0.0
    _load_lock = threading.Lock()

    # A few well-known kokoro voice ids (af_* American, bf_* British, etc.)
    KNOWN_VOICES = [
        "af_heart", "af_bella", "af_nicole", "af_sarah",
        "am_adam", "am_michael", "bf_emma", "bf_isabella", "bm_george",
    ]

    def is_available(self) -> bool:
        if type(self)._pipeline is not None:
            return True
        with type(self)._load_lock:
            if type(self)._pipeline is not None:
                return True
            if (type(self)._load_error
                    and time.monotonic() - type(self)._load_failed_at
                    < _LOAD_RETRY_S):
                return False
            try:
                from kokoro import KPipeline  # type: ignore[import-not-found]
            except ImportError as exc:
                # P51B8-B: status showed the raw module error
                # ("No module named 'kokoro'") to customers.
                type(self)._load_error = (
                    "Local speech is not set up on this Sangam yet "
                    "(an extra component is missing), so this "
                    "engine cannot speak. Use another speech "
                    "engine, or finish the local speech setup, "
                    "then try again.")
                # Packet0 first-open (FO-2): a missing optional
                # component is an expected state the UI already
                # explains in plain words; it must not print a raw
                # module warning into the startup window.
                logger.info("kokoro not installed: %s", exc)
                type(self)._load_failed_at = time.monotonic()
                return False
            try:
                # lang_code 'a' = American English; pipeline downloads weights lazily.
                type(self)._pipeline = KPipeline(lang_code="a")
                type(self)._load_error = ""
                return True
            except Exception as exc:  # noqa: BLE001
                type(self)._load_error = str(exc)
                type(self)._load_failed_at = time.monotonic()
                logger.warning("kokoro init failed: %s", exc)
                return False

    def synthesize(self, text: str, voice_id: str | None = None,
                   speed: float | None = None) -> tuple[bytes, str]:
        from ..config import settings

        if not self.is_available():
            raise RuntimeError(f"kokoro unavailable: {type(self)._load_error}")
        voice = voice_id or settings.VOICE_KOKORO_VOICE
        pipeline = type(self)._pipeline
        assert pipeline is not None
        # Defensive clamp for direct callers (the route bounds speed
        # to 0.5-2.0; NaN/inf/negative must never reach the pipeline).
        rate = speed if (speed and math.isfinite(speed)) else 1.0
        rate = min(max(rate, 0.25), 4.0)
        chunks: list[bytes] = []
        total = 0
        sample_rate = 24000
        # kokoro streams per-sentence; concatenate into one wav.
        # P8-MEDIA-1: kokoro's pipeline takes a real speed multiplier.
        for _gs, _ps, audio in pipeline(text, voice=voice, speed=rate):  # type: ignore[operator]
            # Clip before int16 conversion: an out-of-range sample
            # used to wrap to the opposite sign (loud click), and
            # NaN converted unpredictably.
            samples = audio.numpy()
            if hasattr(samples, "clip"):
                samples = samples.clip(-1.0, 1.0)
            pcm = (samples * 32767).astype("<i2").tobytes()
            total += len(pcm)
            if total > MAX_AUDIO_BYTES:
                raise RuntimeError(
                    "synthesised audio too large "
                    f"(over {MAX_AUDIO_BYTES} bytes); shorten the text")
            chunks.append(pcm)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(b"".join(chunks))
        return buf.getvalue(), "audio/wav"

    def list_voices(self) -> list[VoiceInfo]:
        return [
            VoiceInfo(id=v, name=v.replace("_", " ").title(), engine="kokoro")
            for v in self.KNOWN_VOICES
        ]


# --- faster-whisper (local STT) -------------------------------------------------

class FasterWhisperSTTEngine:
    """Local speech-to-text. First use downloads the model (tiny ~75MB)."""

    name = "faster-whisper"
    # P31-PERF: class-level cache, same reason as Kokoro above.
    _model: object = None
    _load_error: str = ""
    _load_failed_at: float = 0.0
    _load_lock = threading.Lock()

    def is_available(self) -> bool:
        if type(self)._model is not None:
            return True
        with type(self)._load_lock:
            if type(self)._model is not None:
                return True
            if (type(self)._load_error
                    and time.monotonic() - type(self)._load_failed_at
                    < _LOAD_RETRY_S):
                return False
            try:
                from faster_whisper import WhisperModel  # type: ignore[import-not-found]
            except ImportError as exc:
                type(self)._load_error = (
                    "Local listening is not set up on this Sangam "
                    "yet (an extra component is missing), so this "
                    "engine cannot hear dictation. Use another "
                    "speech engine, or finish the local speech "
                    "setup, then try again.")
                logger.info("faster-whisper not installed: %s", exc)
                type(self)._load_failed_at = time.monotonic()
                return False
            try:
                from ..config import settings

                type(self)._model = WhisperModel(settings.VOICE_WHISPER_MODEL, device="cpu", compute_type="int8")
                type(self)._load_error = ""
                return True
            except Exception as exc:  # noqa: BLE001
                type(self)._load_error = str(exc)
                type(self)._load_failed_at = time.monotonic()
                logger.warning("faster-whisper init failed: %s", exc)
                return False

    def transcribe(self, audio: bytes, filename: str = "audio.webm",
                   language: str | None = None,
                   task: str | None = None,
                   translate_to_english: bool = False) -> str:
        text, _language = self.transcribe_with_language(
            audio, filename, language=language,
            task="translate" if translate_to_english else task)
        return text

    def transcribe_with_language(
        self, audio: bytes, filename: str = "audio.webm",
        language: str | None = None, task: str | None = None,
        translate_to_english: bool = False,
    ) -> tuple[str, str | None]:
        """Transcribe and report the language faster-whisper detected.

        P51-C dictation: task="translate" is Whisper's own speech
        translation (Hindi/Hinglish speech -> English text) on this
        computer — real engine work, never a guessed translation.

        Returns (text, language) where language is the BCP-47-ish code
        from ``info.language`` (e.g. "en", "fr") or None when the model
        reports none.
        """
        if not self.is_available():
            raise RuntimeError(f"faster-whisper unavailable: {type(self)._load_error}")
        import tempfile, os

        model = type(self)._model
        assert model is not None
        suffix = _safe_audio_suffix(filename)
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(audio)
            tmp_path = tmp.name
        try:
            # P8-MEDIA-1: an explicit language hint skips detection.
            kwargs = {"beam_size": 5, "language": language}
            if task == "translate" or translate_to_english:
                kwargs["task"] = "translate"
            segments, info = model.transcribe(tmp_path, **kwargs)  # type: ignore[operator]
            text = " ".join(s.text.strip() for s in segments).strip()
            return text, getattr(info, "language", None) or None
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


# --- OpenAI-compatible audio server --------------------------------------------

class OpenAIAudioEngine:
    """TTS + STT via any OpenAI-compatible /v1/audio/* server.

    Covers OpenAI itself, a locally-running the voice studio backend
    (POST /v1/audio/speech, POST /v1/audio/transcriptions,
    GET /v1/audio/voices), speaches, and similar servers.
    """

    name = "openai"

    def __init__(self) -> None:
        self._voices_cache: list[VoiceInfo] = []

    def _config(self) -> tuple[str, str | None]:
        from ..config import settings

        base = (settings.VOICE_OPENAI_BASE_URL or "").rstrip("/")
        return base, settings.VOICE_OPENAI_API_KEY

    # -- TTS side --
    def is_available_tts(self) -> bool:
        base, _ = self._config()
        return bool(base)

    def synthesize(self, text: str, voice_id: str | None = None,
                   speed: float | None = None) -> tuple[bytes, str]:
        import httpx

        from ..config import settings

        base, api_key = self._config()
        if not base:
            raise RuntimeError(
                "Voice is not set up on this Sangam yet, so "
                "nothing was spoken or heard. Connect a voice "
                "service in Voice settings, or use the local "
                "voice, then try again.")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        body = {
            "model": settings.VOICE_OPENAI_TTS_MODEL,
            "input": text,
            "voice": voice_id or "alloy",
            "response_format": "wav",
        }
        if speed and speed != 1.0:
            body["speed"] = speed  # P8-MEDIA-1: real API parameter
        # P31-PERF: streamed + capped (was resp.content whole).
        with httpx.stream(
            "POST", f"{base}/v1/audio/speech",
            json=body, headers=headers, timeout=120,
        ) as resp:
            resp.raise_for_status()
            return _read_capped(resp), "audio/wav"

    def list_voices(self) -> list[VoiceInfo]:
        import httpx

        if self._voices_cache:
            return list(self._voices_cache)  # copy: caller may mutate
        base, api_key = self._config()
        if not base:
            return []
        try:
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            with httpx.stream(
                "GET", f"{base}/v1/audio/voices",
                headers=headers, timeout=15,
            ) as resp:
                if resp.status_code == 404:
                    # Plain OpenAI has no voices endpoint; use stock voices.
                    return [VoiceInfo(id=v, name=v.title(), engine="openai") for v in ("alloy", "echo", "fable", "onyx", "nova", "shimmer")]
                resp.raise_for_status()
                data = json.loads(_read_capped(resp, 4 * 1024 * 1024))
            # P31-PERF: wrong-shape JSON from a broken server degrades
            # to no voices, never an AttributeError/TypeError crash.
            if not isinstance(data, dict):
                return []
            items = data.get("voices") or data.get("data") or []
            if not isinstance(items, list):
                return []
            voices = [
                VoiceInfo(
                    id=str(v.get("id") or v.get("voice_id") or v.get("name", "")),
                    name=str(v.get("name") or v.get("id", "")),
                    engine="openai",
                    language=str(v.get("language", "en")),
                )
                for v in items
                if isinstance(v, dict)
            ]
            self._voices_cache = voices or self._voices_cache
            return list(self._voices_cache)
        except Exception as exc:  # noqa: BLE001
            logger.debug("openai voices list failed: %s", exc)
            return []

    # -- STT side --
    def is_available_stt(self) -> bool:
        base, _ = self._config()
        return bool(base)

    def transcribe(self, audio: bytes, filename: str = "audio.webm",
                   language: str | None = None,
                   task: str | None = None,
                   translate_to_english: bool = False) -> str:
        text, _language = self.transcribe_with_language(
            audio, filename, language=language,
            task="translate" if translate_to_english else task)
        return text

    def transcribe_with_language(
        self, audio: bytes, filename: str = "audio.webm",
        language: str | None = None, task: str | None = None,
        translate_to_english: bool = False,
    ) -> tuple[str, str | None]:
        """Transcribe via verbose_json so the server reports its language.

        P51-C dictation: task="translate" uses the server's real
        /v1/audio/translations endpoint (speech -> English text).

        Returns (text, language) where language is the server-reported
        code (e.g. "english" from OpenAI's verbose_json) or None.
        """
        import httpx

        from ..config import settings

        base, api_key = self._config()
        if not base:
            raise RuntimeError(
                "Voice is not set up on this Sangam yet, so "
                "nothing was spoken or heard. Connect a voice "
                "service in Voice settings, or use the local "
                "voice, then try again.")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        translate = task == "translate" or translate_to_english
        form = {"model": settings.VOICE_OPENAI_STT_MODEL,
                "response_format": "verbose_json"}
        if language and not translate:
            form["language"] = language  # P8-MEDIA-1: ISO hint
        endpoint = "translations" if translate else "transcriptions"
        with httpx.stream(
            "POST", f"{base}/v1/audio/{endpoint}",
            data=form,
            files={"file": (_safe_upload_name(filename), audio)},
            headers=headers,
            timeout=180,
        ) as resp:
            resp.raise_for_status()
            data = json.loads(_read_capped(resp, 16 * 1024 * 1024))
        # P31-PERF: wrong-shape JSON is a plain engine error, not a
        # crash on .get().
        if not isinstance(data, dict):
            raise RuntimeError(
                "voice engine returned an unexpected transcription "
                "response (not a JSON object)")
        text = data.get("text", "")
        language = data.get("language")
        return (str(text).strip() if text is not None else "",
                language if isinstance(language, str) and language else None)

    # Protocol compat: is_available dispatches on kind via attribute set by service.
    def is_available(self) -> bool:  # type: ignore[override]
        return self.is_available_tts()


# --- registry -------------------------------------------------------------------

_TTS_PREFERENCE = ("kokoro", "local", "openai")
_STT_PREFERENCE = ("faster-whisper", "local", "openai")


def _build_tts(name: str) -> TTSEngine | None:
    if name == "kokoro":
        return KokoroTTSEngine()
    if name == "local":
        # P3-9: local speech engine over HTTP (VoiceStudio local-API
        # shape). Available only when a base URL is configured (env or
        # per-request override) and the engine answers its probe.
        return resolve_local_engine()  # type: ignore[return-value]
    if name == "openai":
        return OpenAIAudioEngine()  # type: ignore[return-value]
    return None


def _build_stt(name: str) -> STTEngine | None:
    if name == "faster-whisper":
        return FasterWhisperSTTEngine()
    if name == "local":
        return resolve_local_engine()  # type: ignore[return-value]
    if name == "openai":
        return OpenAIAudioEngine()  # type: ignore[return-value]
    return None


def resolve_tts_engine(configured: str) -> TTSEngine | None:
    """Pick a TTS engine. 'auto' tries each in preference order."""
    names = _TTS_PREFERENCE if configured == "auto" else (configured,)
    for name in names:
        engine = _build_tts(name)
        if engine is not None and engine.is_available():
            return engine
    return None


def resolve_stt_engine(configured: str) -> STTEngine | None:
    names = _STT_PREFERENCE if configured == "auto" else (configured,)
    for name in names:
        engine = _build_stt(name)
        if engine is not None and engine.is_available():
            return engine
    return None


def describe_engines() -> list[EngineStatus]:
    """Availability report for /api/voice/status (probes are cached)."""
    out: list[EngineStatus] = []
    kokoro = KokoroTTSEngine()
    out.append(EngineStatus("kokoro", "tts", kokoro.is_available(), KokoroTTSEngine._load_error))
    whisper = FasterWhisperSTTEngine()
    out.append(EngineStatus("faster-whisper", "stt", whisper.is_available(), FasterWhisperSTTEngine._load_error))
    oa = OpenAIAudioEngine()
    from ..config import settings

    base = settings.VOICE_OPENAI_BASE_URL
    out.append(EngineStatus(
        "openai", "tts+stt", oa.is_available(),
        "" if base else (
            "No online speech service is connected yet. Add one "
            "in Voice settings, then try again."),
    ))
    # P3-9: local speech engine (VoiceStudio local-API shape). Only
    # probed when a base URL is configured, so the common no-engine
    # case costs no network call.
    local_base = configured_base_url()
    local = resolve_local_engine()
    out.append(EngineStatus(
        "local-speech", "tts+stt",
        bool(local and local.is_available()),
        "" if local_base else (
            "No local speech engine is connected yet. Add its "
            "address in Voice settings, then try again."
        ),
    ))
    return out
