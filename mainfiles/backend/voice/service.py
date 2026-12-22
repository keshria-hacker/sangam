"""
voice/service.py — high-level voice operations over the engine registry.

Thin, never-raise-at-import layer: engine resolution is cached per process,
failures surface as VoiceError with a human-readable message the API turns
into a 502/503.
"""
from __future__ import annotations

import logging
import re

from backend.voice_engine import (
    configured_base_url,
    get_request_base_url,
    reset_local_engine_for_testing,
)

from ..config import settings
from ..feature_flags import is_enabled
from .engines import (
    EngineStatus,
    VoiceInfo,
    describe_engines,
    resolve_stt_engine,
    resolve_tts_engine,
)

logger = logging.getLogger(__name__)


class VoiceError(RuntimeError):
    """A voice operation failed in a way the user can act on."""


def _plain_engine_error(exc: Exception) -> str:
    """Engine failure text, secret-scrubbed (FIX15-BACKEND).

    Engine exceptions ride into API 503 details and voice-note
    responses; an httpx error carries the request URL, which can
    hold userinfo or a key, and provider bodies can echo the key
    itself. The canonical scrub knows those shapes."""
    from ..response_events import redact_secrets

    return redact_secrets(str(exc))[:500]


_tts_engine = None
_stt_engine = None
_tts_resolved = False
_stt_resolved = False


def reset_voice_for_testing() -> None:
    global _tts_engine, _stt_engine, _tts_resolved, _stt_resolved
    _tts_engine = _stt_engine = None
    _tts_resolved = _stt_resolved = False
    reset_local_engine_for_testing()


def _is_local_speech(engine: object | None) -> bool:
    return getattr(engine, "name", None) == "local-speech"


def _tts() -> object | None:
    global _tts_engine, _tts_resolved
    # P3-9: a per-request local-engine override (the caller's own
    # voiceEngineBaseUrl setting) must win over the cached engine, and
    # must not leak into the next request once the override is gone.
    # The cached engine is re-resolved whenever what it points at no
    # longer matches the effective base URL.
    override = get_request_base_url()
    effective = configured_base_url()
    if _is_local_speech(_tts_engine):
        if getattr(_tts_engine, "base_url", None) != effective:
            _tts_engine, _tts_resolved = None, False
    elif override:
        _tts_engine, _tts_resolved = None, False
    if not _tts_resolved:
        _tts_engine = resolve_tts_engine(
            "local" if override else settings.VOICE_TTS_ENGINE
        )
        _tts_resolved = True
        logger.info("voice TTS engine: %s", getattr(_tts_engine, "name", None))
    return _tts_engine


def _stt() -> object | None:
    global _stt_engine, _stt_resolved
    override = get_request_base_url()
    effective = configured_base_url()
    if _is_local_speech(_stt_engine):
        if getattr(_stt_engine, "base_url", None) != effective:
            _stt_engine, _stt_resolved = None, False
    elif override:
        _stt_engine, _stt_resolved = None, False
    if not _stt_resolved:
        _stt_engine = resolve_stt_engine(
            "local" if override else settings.VOICE_STT_ENGINE
        )
        _stt_resolved = True
        logger.info("voice STT engine: %s", getattr(_stt_engine, "name", None))
    return _stt_engine


def _clean_for_tts(text: str) -> str:
    """Strip markdown/code that sounds bad spoken aloud.

    FIX8-CHAT: this server path (voice answers, studio, lesson
    player) spoke raw markdown the frontend cleaner already
    handled — unclosed/tilde fences in full, URLs letter by
    letter, table pipes, footnote markers, entities by name.
    Same floor as cleanForSpeech in voice/controller.js.
    """
    import html as _html

    def _spoken_link(match: re.Match) -> str:
        # Keep sentence punctuation (and an unmatched closing
        # paren) the URL sat in; speak only "link".
        url, trail = match.group(0), ""
        while url and url[-1] in ".,!?;:":
            trail, url = url[-1] + trail, url[:-1]
        while url.endswith(")") and url.count(")") > url.count("("):
            trail, url = ")" + trail, url[:-1]
        return "link" + trail

    text = re.sub(r"```[\s\S]*?(?:```|$)", " [code omitted] ", text)
    text = re.sub(r"~~~[\s\S]*?(?:~~~|$)", " [code omitted] ", text)
    # FIX9-CHAT: <mailto:…> vanished into the HTML strip below.
    text = re.sub(r"<mailto:([^>\s]+)>", r"\1", text, flags=re.I)
    text = re.sub(r"<([\w.+-]+@[\w-]+(?:\.[\w-]+)+)>", r"\1", text)
    text = re.sub(r"<https?://[^>\s]+>", "link", text)
    # FIX10-CHAT: only tag-shaped spans are markup — '5 < 6 and
    # 7 > 4' was spoken as '5 4', the comparison eaten as a tag.
    text = re.sub(r"<!--[\s\S]*?-->|<\/?[A-Za-z][^>]*>|<![^>]*>", " ", text)
    text = _html.unescape(text)
    text = re.sub(r"&[a-z]+;", " ", text, flags=re.I)
    # FIX11-CHAT: nested quotes, ##Title, a_b_c, and a URL's
    # sentence-ending full stop were spoken raw or eaten.
    text = re.sub(r"^\s*(?:>\s?)+", "", text, flags=re.M)
    text = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+\[[ xX]\]\s+", "",
                  text, flags=re.M)
    # FIX33-BACKEND: a bare checkbox line ("[ ] todo", "[x] done"
    # with no list marker) was spoken bracket-and-all.
    text = re.sub(r"^\s*\[[ xX]\]\s+", "", text, flags=re.M)
    text = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", text, flags=re.M)
    text = re.sub(r"^\s*(?:-{3,}|\*{3,}|_{3,}|=+)\s*$", " ",
                  text, flags=re.M)
    text = re.sub(
        r"^\s*(?:\|?\s*:?-{3,}:?\s*)+(?:\|\s*:?-{3,}:?\s*)*\|?\s*$",
        " ", text, flags=re.M)
    text = re.sub(r"^\[\^[^\]]+\]:\s*", "", text, flags=re.M)
    text = re.sub(r"\[\^[^\]]+\]", "", text)
    text = re.sub(r"\bwww\.\S+", _spoken_link, text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"^\[(?!\^)[^\]]+\]:\s*\S+.*$", " ",
                  text, flags=re.M)
    text = re.sub(r"!\[([^\]]*)\]\((?:[^()]|\([^()]*\))*\)",
                  r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\((?:[^()]|\([^()]*\))*\)",
                  r"\1", text)
    text = re.sub(r"!?\[([^\]]+)\]\[[^\]]*\]", r"\1", text)
    text = re.sub(r"\$\$([^$]+)\$\$", r"\1", text)
    # FIX9-CHAT: "$5 and $10" / "$5. Tax is $1." paired as maths
    # and both dollar signs vanished. A body starting with a
    # digit is money, not maths.
    text = re.sub(r"\$([^$\n]+)\$",
                  lambda m: m.group(1)
                  if re.search(r"[A-Za-z\\^_{}]", m.group(1))
                  and not m.group(1)[:1].isdigit()
                  else m.group(0), text)
    text = re.sub(r"https?://\S+", _spoken_link, text)
    # FIX13-CHAT: table edge pipes became leading/trailing commas
    # (", Name , City ,") and emoji were spoken by name.
    text = re.sub(r"(?m)^\s*\|\s*", "", text)
    text = re.sub(r"(?m)\s*\|\s*$", "", text)
    text = text.replace("|", ", ")
    text = re.sub(r"\s+,", ",", text)
    text = re.sub(r"(?:,\s*){2,}", ", ", text)
    text = re.sub(
        r"[\U0001F000-\U0001FAFF☀-➿️‍]+", " ", text)
    text = re.sub(r"([A-Za-z0-9])_(?=[A-Za-z0-9])", r"\1 ", text)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"[*_~]{1,3}", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _accepts(fn, param: str) -> bool:
    import inspect

    try:
        return param in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def tts_speed_supported() -> bool:
    """True when the active TTS engine takes a real speed parameter."""
    engine = _tts()
    return bool(engine) and _accepts(engine.synthesize, "speed")  # type: ignore[union-attr]


def _no_tts_message() -> str:
    """Plain no-engine state with a next step (P51B11-B:
    chunked TTS said only "No TTS engine available.")."""
    local_base = configured_base_url()
    if local_base:
        return (
            f"Local speech engine at {local_base} is unreachable. "
            "Check the engine is running, then Test connection "
            "in Voice settings.")
    return (
        "No TTS engine available — spoken replies are not set "
        "up on this Sangam yet, so nothing was spoken. Set up "
        "a local speech engine in Settings, then try again.")


def synthesize(text: str, voice_id: str | None = None,
               speed: float | None = None) -> tuple[bytes, str]:
    """Text -> (wav_bytes, mime). Raises VoiceError on any failure."""
    cleaned = _clean_for_tts(text)
    if not cleaned:
        raise VoiceError("Nothing to speak: empty text.")
    if len(cleaned) > settings.VOICE_MAX_TTS_CHARS:
        raise VoiceError(
            f"Text too long for TTS ({len(cleaned)} > {settings.VOICE_MAX_TTS_CHARS} chars)."
        )
    engine = _tts()
    if engine is None:
        raise VoiceError(_no_tts_message())
    # FIX9-CHAT: a non-finite/absurd speed never reaches an engine.
    import math as _math

    if not isinstance(speed, (int, float)) or isinstance(speed, bool) \
            or not _math.isfinite(speed) or speed <= 0:
        speed = None
    else:
        speed = min(2.0, max(0.5, float(speed)))
    try:
        # P8-MEDIA-1: speed goes only to engines that accept it
        # (kokoro / OpenAI-compat); others keep their natural pace and
        # the route reports speed_applied=false instead of pretending.
        if speed and _accepts(engine.synthesize, "speed"):  # type: ignore[union-attr]
            audio, mime = engine.synthesize(cleaned, voice_id, speed=speed)  # type: ignore[union-attr]
        else:
            audio, mime = engine.synthesize(cleaned, voice_id)  # type: ignore[union-attr]
    except VoiceError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("TTS synthesis failed: %s", exc)
        raise VoiceError(f"Speech synthesis failed: {_plain_engine_error(exc)}") from exc
    # FIX9-CHAT: empty/non-bytes audio is a plain failure here,
    # not a silent no-sound success downstream.
    if not isinstance(audio, (bytes, bytearray)) or not audio:
        raise VoiceError("Speech synthesis failed: the engine returned no audio.")
    return bytes(audio), mime if isinstance(mime, str) and mime else "audio/wav"


def stt_supports_translate() -> bool:
    engine = _stt()
    return bool(engine) and _accepts(
        engine.transcribe, "translate_to_english")  # type: ignore[union-attr]


def transcribe(audio: bytes, filename: str = "audio.webm",
               language: str | None = None,
               translate_to_english: bool = False) -> str:
    """Audio bytes -> transcript text. Raises VoiceError on any failure."""
    if not audio:
        raise VoiceError("Empty audio.")
    engine = _stt()
    if engine is None:
        local_base = configured_base_url()
        if local_base:
            raise VoiceError(
                f"Local speech engine at {local_base} is unreachable. "
                "Check the engine is running, then Test connection in Voice settings."
            )
        raise VoiceError(
            "No STT engine available — voice typing is not set up on "
            "this Sangam yet, so nothing was transcribed and your "
            "recording was not sent anywhere. Set up a local speech "
            "engine in Settings, then try again."
        )
    try:
        # P8-MEDIA-1/P51-B: hints only to engines that accept them.
        kwargs = {}
        if language and _accepts(engine.transcribe, "language"):  # type: ignore[union-attr]
            kwargs["language"] = language
        if translate_to_english and _accepts(  # type: ignore[union-attr]
                engine.transcribe, "translate_to_english"):
            kwargs["translate_to_english"] = True
        text = engine.transcribe(audio, filename, **kwargs)  # type: ignore[union-attr]
    except VoiceError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("STT transcription failed: %s", exc)
        raise VoiceError(f"Transcription failed: {_plain_engine_error(exc)}") from exc
    # FIX9-CHAT: a non-string engine return is a plain VoiceError,
    # never an AttributeError leaking as a 500.
    if not isinstance(text, str) or not text.strip():
        raise VoiceError("No speech detected in the audio.")
    return text.strip()


def transcribe_with_language(
    audio: bytes, filename: str = "audio.webm"
) -> tuple[str, str | None]:
    """Audio bytes -> (transcript text, language code | None).

    Uses the STT engine's own language report when it has one
    (``transcribe_with_language`` on the engine — faster-whisper's
    ``info.language``, OpenAI verbose-JSON ``language``); engines
    without the method fall back to plain ``transcribe`` with language
    None. Raises VoiceError exactly like :func:`transcribe`.
    """
    if not audio:
        raise VoiceError("Empty audio.")
    engine = _stt()
    if engine is None:
        local_base = configured_base_url()
        if local_base:
            raise VoiceError(
                f"Local speech engine at {local_base} is unreachable. "
                "Check the engine is running, then Test connection in Voice settings."
            )
        raise VoiceError(
            "No STT engine available — voice typing is not set up on "
            "this Sangam yet, so nothing was transcribed and your "
            "recording was not sent anywhere. Set up a local speech "
            "engine in Settings, then try again."
        )
    fn = getattr(engine, "transcribe_with_language", None)
    try:
        if fn is None:
            text = engine.transcribe(audio, filename)  # type: ignore[union-attr]
            language = None
        else:
            text, language = fn(audio, filename)
    except VoiceError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("STT transcription failed: %s", exc)
        raise VoiceError(f"Transcription failed: {_plain_engine_error(exc)}") from exc
    if not isinstance(text, str) or not text.strip():
        raise VoiceError("No speech detected in the audio.")
    return text.strip(), _normalize_language(language)


def transcribe_dictation(audio: bytes, filename: str = "audio.webm",
                         language: str | None = None,
                         translate_to_english: bool = False) -> dict:
    """P51-C voice-note dictation: speech -> editable prompt text.

    With translate_to_english, an engine that really translates
    (Whisper task=translate locally, or an OpenAI-compatible
    /audio/translations server) returns clean English in one pass —
    Hindi/Hinglish speech lands as an English prompt the user edits
    before sending. An engine without translation returns its plain
    transcript plus an honest note; a translation is never invented.
    If the translation pass itself fails, the plain transcript is
    returned with a note instead of losing the dictation.
    Returns {text, language, translated, translation_note}.
    """
    if not translate_to_english:
        text = transcribe(audio, filename, language=language)
        return {"text": text, "language": language,
                "translated": False, "translation_note": None}
    engine = _stt()
    fn = getattr(engine, "transcribe_with_language", None) if engine else None
    if engine is None or fn is None or not _accepts(fn, "task"):
        # No engine raises the plain no-engine VoiceError via
        # transcribe(); a non-translating engine gives its transcript.
        text = transcribe(audio, filename, language=language)
        return {"text": text, "language": language, "translated": False,
                "translation_note": (
                    "This speech engine cannot translate to English, "
                    "so your words are shown exactly as heard. Edit "
                    "them before sending.")}
    try:
        text, detected = fn(audio, filename, language=language,
                            task="translate")
    except VoiceError:
        raise
    except Exception as exc:  # noqa: BLE001 — fall back, never lose it
        logger.warning("STT translation failed: %s", exc)
        text = transcribe(audio, filename, language=language)
        return {"text": text, "language": language, "translated": False,
                "translation_note": (
                    "Translation to English did not work this time, "
                    "so your words are shown exactly as heard. Edit "
                    "them before sending.")}
    if not isinstance(text, str) or not text.strip():
        raise VoiceError("No speech detected in the audio.")
    return {"text": text.strip(),
            "language": _normalize_language(detected) or language,
            "translated": True, "translation_note": None}


def _normalize_language(language: str | None) -> str | None:
    """Normalise an engine-reported language to a 2-letter code.

    faster-whisper already reports codes ("en"); OpenAI verbose_json
    reports words ("english"). Only the server's own report is mapped —
    an unrecognised value passes through unchanged, never invented.
    """
    if not isinstance(language, str) or not language.strip():
        return None
    code = language.strip().lower().replace("_", "-")
    _WORDS = {
        "english": "en", "french": "fr", "german": "de", "spanish": "es",
        "italian": "it", "portuguese": "pt", "dutch": "nl",
        # P51B3-A: Hindi is this user's first dictation language —
        # "hindi" stayed a word while "english" became "en", and
        # "en-US" never equalled "en", so an English prompt was
        # reported as not-English (english_prompt false).
        "hindi": "hi", "urdu": "ur", "bengali": "bn", "tamil": "ta",
        "telugu": "te", "marathi": "mr", "gujarati": "gu",
        "kannada": "kn", "malayalam": "ml", "punjabi": "pa",
    }
    if code in _WORDS:
        return _WORDS[code]
    # Region/script suffix is not a different language here.
    primary = code.split("-")[0]
    if 2 <= len(primary) <= 3 and primary.isalpha():
        return primary
    return code


def detect_audio_language(audio: bytes, filename: str = "audio.webm") -> dict:
    """Detect the language of a spoken recording (SG-0684, D-VOICE2-3).

    Engine-reported language wins when the STT engine reports one
    (``source: "engine"``); otherwise the local stopword detector runs
    over the transcript (``source: "local"``); when neither can say,
    ``language`` is None and ``source`` is ``"unknown"`` — never
    guessed, never read from the filename or MIME type.
    """
    from .langdetect import detect_language

    text, engine_language = transcribe_with_language(audio, filename)
    if engine_language:
        return {"transcript": text, "language": engine_language,
                "confidence": 1.0, "source": "engine"}
    detected = detect_language(text)
    if detected["language"]:
        return {"transcript": text, "language": detected["language"],
                "confidence": detected["confidence"], "source": "local"}
    return {"transcript": text, "language": None,
            "confidence": detected["confidence"], "source": "unknown"}


def list_voices() -> list[VoiceInfo]:
    engine = _tts()
    if engine is None:
        return []
    try:
        return engine.list_voices()  # type: ignore[union-attr]
    except Exception as exc:  # noqa: BLE001
        logger.debug("list_voices failed: %s", exc)
        return []


def voice_status() -> dict:
    """Status payload for GET /api/voice/status."""
    engines: list[EngineStatus] = describe_engines()
    tts = _tts()
    stt = _stt()
    return {
        "enabled": is_enabled("voice"),
        "tts_engine": getattr(tts, "name", None),
        "tts_speed_supported": bool(tts) and _accepts(tts.synthesize, "speed"),  # type: ignore[union-attr]
        "stt_language_hint_supported": bool(stt) and _accepts(stt.transcribe, "language"),  # type: ignore[union-attr]
        "stt_translate_supported": bool(stt) and _accepts(
            getattr(stt, "transcribe_with_language", stt.transcribe), "task"),  # type: ignore[union-attr]
        "max_tts_chars": settings.VOICE_MAX_TTS_CHARS,
        "stt_engine": getattr(stt, "name", None),
        "engines": [
            {"name": e.name, "kind": e.kind, "available": e.available, "detail": e.detail}
            for e in engines
        ],
    }


def synthesize_chunked(text: str, voice_id: str | None = None,
                       max_chars: int = 800, gap_ms: int = 250) -> dict:
    """Long-form TTS: chunk at sentence/clause boundaries, synthesise
    each chunk, join same-format WAV chunks with silence gaps.

    Returns {chunks, audio, mime} on success. Non-WAV engine output
    raises VoiceError rather than producing a corrupt join.
    """
    from ..media_pipeline.audio import chunk_text, join_wav_bytes
    cleaned = _clean_for_tts(text)
    if not cleaned:
        raise VoiceError("Nothing to speak: empty text.")
    chunks = chunk_text(cleaned, max_chars=max_chars)
    engine = _tts()
    if engine is None:
        raise VoiceError(_no_tts_message())
    parts, mime = [], None
    for chunk in chunks:
        # FIX10-CHAT: same plain-failure floor as synthesize() —
        # an engine exception/empty chunk escaped raw or joined
        # into silent/corrupt audio, and only the LAST chunk's
        # mime was checked (mixed formats joined anyway).
        try:
            audio, chunk_mime = engine.synthesize(chunk["text"], voice_id)  # type: ignore[union-attr]
        except VoiceError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise VoiceError(f"Speech synthesis failed: {_plain_engine_error(exc)}") from exc
        if not isinstance(audio, (bytes, bytearray)) or not audio:
            raise VoiceError(
                "Speech synthesis failed: the engine returned no audio.")
        if not isinstance(chunk_mime, str) or "wav" not in chunk_mime:
            raise VoiceError(
                f"Chunked TTS needs WAV output to join chunks safely; "
                f"engine returned {chunk_mime}. Synthesise chunks "
                "individually instead.")
        parts.append(bytes(audio))
        mime = chunk_mime
    try:
        joined = join_wav_bytes(parts, gap_ms=gap_ms) if len(parts) > 1 else parts[0]
    except ValueError as exc:
        raise VoiceError(str(exc)) from exc
    return {"chunks": chunks, "audio": joined, "mime": mime or "audio/wav",
            "gaps_ms": [gap_ms] * (len(parts) - 1)}


def describe_recipient(kind: str) -> dict[str, str] | None:
    """Per-call recipient record for a voice engine (SG-0139, D-SN-14).

    Resolves through the SAME ``_tts()`` / ``_stt()`` selection that
    ``synthesize`` / ``transcribe`` use, so the recorded recipient is
    the engine the audio/text is actually passed to — never invented.
    Returns ``{"provider", "engine", "endpoint"}`` or None when no
    engine resolves (the caller then fails with VoiceError, and no
    recipient is recorded). Provider: ``local`` for on-device engines
    (kokoro / faster-whisper); for the OpenAI-compatible engine the
    provider is ``openai`` when the configured base host is
    ``api.openai.com`` and ``openai-compatible`` otherwise, with the
    base host as ``endpoint`` — the engine posts to any configured
    server, so the host is the honest recipient, not the brand.
    """
    from urllib.parse import urlparse

    engine = _tts() if kind == "tts" else _stt() if kind == "stt" else None
    if engine is None:
        return None
    name = getattr(engine, "name", None) or "unknown"
    if name in ("kokoro", "faster-whisper"):
        return {"provider": "local", "engine": name, "endpoint": "local"}
    if name == "local-speech":
        # P3-9: the local speech engine is a separate local service;
        # the endpoint is its own base URL, never a brand name.
        base = configured_base_url() or "local"
        return {"provider": "local", "engine": name, "endpoint": base}
    if name == "openai":
        base = (settings.VOICE_OPENAI_BASE_URL or "").strip()
        host = urlparse(base).hostname if base else ""
        provider = "openai" if host == "api.openai.com" else "openai-compatible"
        return {"provider": provider, "engine": name, "endpoint": host or base or "unconfigured"}
    return {"provider": "unknown", "engine": name, "endpoint": "unknown"}


def transcribe_segments(audio: bytes, filename: str = "audio.webm") -> list[dict]:
    """Timed ASR segments, when the STT engine exposes them.

    Sangam's current engines return plain text only, so this raises a
    VoiceError saying timed segments are unavailable — callers (true
    dubbing) must supply timed segments instead of receiving invented
    timings. An engine that implements ``transcribe_segments`` is used
    when present.
    """
    engine = _stt()
    if engine is None:
        raise VoiceError("No STT engine available.")
    fn = getattr(engine, "transcribe_segments", None)
    if fn is None:
        raise VoiceError(
            "The active STT engine returns plain text only, without timings. "
            "True dubbing needs timed segments: supply segments explicitly "
            "to /voice/dub, or use an STT engine that exposes segments.")
    return fn(audio, filename)
