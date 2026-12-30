"""
voice_engine.py — local speech-engine adapter (Phase 3 P3-9).

Talks to a locally-run speech engine over HTTP, using the VoiceStudio
"local API" interface shape (debpalash/VoiceStudio, AGPL-3.0 — interface
shape only; no VoiceStudio code is vendored or copied, and the engine
itself stays a SEPARATE local service that the user runs themselves,
never part of Sangam).

Engine-agnostic contract (any local server implementing it works):

- ``GET {base}/health`` — engine probe. A JSON body may carry
  ``name`` / ``engine`` / ``engine_name`` and ``version``; a 200 with
  any body counts as reachable, and a 404 falls back to ``GET {base}/``
  (some minimal servers expose no /health). No name/version in the
  body means name ``"local-speech-engine"`` and version ``None`` —
  never invented.
- ``POST {base}/tts`` — JSON ``{"text": ..., "voice": ...}``.
  Returns audio bytes (``audio/*`` content type), or JSON
  ``{"audio_base64": ..., "mime": "audio/wav"}``.
- ``POST {base}/stt`` — multipart form, ``file`` field with the audio.
  Returns JSON ``{"text": ...}`` (a ``text/plain`` body is also
  accepted). The transcript is the engine's own text, verbatim.
- ``GET {base}/voices`` — optional; JSON ``{"voices": [{"id",
  "name", "language"}]}`` or a bare list. 404 / failure means "no
  voice list", never an error for TTS/STT.

Honesty rules: when nothing is configured or reachable the adapter
reports unavailable — it never fakes an engine, never synthesises
audio locally, and never invents a transcript. Every failure raises
``RuntimeError`` (or returns ``reachable: False`` from detection) so
callers surface the honest "no engine" state.

Configuration precedence for the base URL:
1. the per-request override (the authenticated user's
   ``voiceEngineBaseUrl`` setting, set by the voice routes from the
   existing per-account settings store);
2. the ``VOICE_LOCAL_ENGINE_URL`` environment setting (operator-set).

Local-only guard: the user-facing routes only ever activate a
per-account base URL whose host is loopback or private
(``is_local_url``) — a local speech engine is a localhost service,
and the Test-connection endpoint must not become a prober for
arbitrary hosts. The operator-set env var is trusted as-is, exactly
like ``VOICE_OPENAI_BASE_URL``.
"""

from __future__ import annotations

import base64
import contextvars
import ipaddress
import logging
from urllib.parse import urlparse

import httpx

from backend.config import settings

logger = logging.getLogger(__name__)

# Request-scoped per-account base URL (set by the voice routes from the
# authenticated user's settings blob; cleared at the end of the request).
_request_base_url: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "p39_local_engine_base_url", default=None
)

# Probe cache: one LocalSpeechEngine instance per base URL, so a TTS
# request does not re-probe the engine it already resolved. The probe
# itself is re-run by is_available(); the cache only avoids rebuilding
# the (stateless) engine object.
_ENGINE_CACHE_MAX = 64
_engine_cache: dict[str, LocalSpeechEngine] = {}


def normalize_base_url(raw: str | None) -> str | None:
    """Normalise a configured base URL, or None when unset/invalid.

    Requires an http(s) URL with a host; a bare hostname without a
    scheme is not guessed at (``localhost:8000`` stays invalid rather
    than silently becoming http://localhost:8000).
    """
    if not raw or not isinstance(raw, str):
        return None
    raw = raw.strip().rstrip("/")
    if not raw:
        return None
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    return raw


def is_local_url(raw: str | None) -> bool:
    """True when the URL points at this machine or the private LAN.

    Loopback (127.0.0.0/8, ::1), RFC-1918 private addresses, link-local
    addresses, and the ``localhost`` / ``*.localhost`` / ``*.local``
    names. Anything else (including a public DNS name that happens to
    resolve privately — the hostname form is checked, not resolved)
    is not local.
    """
    base = normalize_base_url(raw)
    if base is None:
        return False
    host = (urlparse(base).hostname or "").lower()
    if host in ("localhost",) or host.endswith(".localhost") or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def get_request_base_url() -> str | None:
    """Per-account base URL for this request, if the routes set one."""
    return _request_base_url.get()


def set_request_base_url(raw: str | None) -> contextvars.Token:
    """Set the per-request override; returns the token to reset it."""
    return _request_base_url.set(normalize_base_url(raw))


def reset_request_base_url(token: contextvars.Token) -> None:
    _request_base_url.reset(token)


def configured_base_url() -> str | None:
    """Effective base URL: per-request override, else the env setting."""
    override = get_request_base_url()
    if override:
        return override
    return normalize_base_url(settings.VOICE_LOCAL_ENGINE_URL)


def detect_engine(base_url: str | None, timeout: float = 5.0) -> dict:
    """Probe a local speech engine. Never raises, never invents.

    Returns ``{"base_url", "reachable", "name", "version", "detail"}``.
    ``reachable`` is True only when the server answers 200 on
    ``/health`` (or, failing that, on ``/``). ``name``/``version``
    come from the health JSON when present, else the generic name
    and ``None``.
    """
    base = normalize_base_url(base_url)
    if base is None:
        return {
            "base_url": None,
            "reachable": False,
            "name": None,
            "version": None,
            "detail": "No local speech engine configured.",
        }
    for path in ("/health", "/"):
        try:
            resp = httpx.get(f"{base}{path}", timeout=timeout)
        except Exception as exc:  # noqa: BLE001 — any transport failure = unreachable
            logger.debug("local speech engine probe %s failed: %s", base, exc)
            return {
                "base_url": base,
                "reachable": False,
                "name": None,
                "version": None,
                "detail": f"Engine at {base} is unreachable ({exc}).",
            }
        if resp.status_code == 200:
            name, version = "local-speech-engine", None
            try:
                data = resp.json()
                if isinstance(data, dict):
                    name = str(
                        data.get("name") or data.get("engine") or data.get("engine_name") or name
                    )
                    version = data.get("version")
                    version = str(version) if version is not None else None
            except (ValueError, TypeError):
                pass
            return {
                "base_url": base,
                "reachable": True,
                "name": name,
                "version": version,
                "detail": f"Engine reachable at {base}.",
            }
        if path == "/health":
            continue
        return {
            "base_url": base,
            "reachable": False,
            "name": None,
            "version": None,
            "detail": f"Engine at {base} answered HTTP {resp.status_code}.",
        }
    return {
        "base_url": base,
        "reachable": False,
        "name": None,
        "version": None,
        "detail": f"Engine at {base} is unreachable.",
    }


class LocalSpeechEngine:
    """TTS + STT against a local speech engine over HTTP.

    ``name`` is ``"local-speech"`` for every engine behind this
    adapter — the adapter is engine-agnostic, so the brand of the
    server behind the URL is not claimed; ``detect_engine`` reports
    whatever name the server itself answers with.
    """

    name = "local-speech"

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = normalize_base_url(base_url) or configured_base_url()

    def is_available(self) -> bool:
        if not self.base_url:
            return False
        return detect_engine(self.base_url, timeout=3.0)["reachable"]

    def status(self) -> dict:
        """Detection payload for this engine's configured URL."""
        return detect_engine(self.base_url)

    def synthesize(self, text: str, voice_id: str | None = None) -> tuple[bytes, str]:
        """Text -> (audio_bytes, mime). Raises RuntimeError on failure."""
        if not self.base_url:
            raise RuntimeError("No local speech engine configured")
        payload: dict[str, str | None] = {"text": text}
        if voice_id:
            payload["voice"] = voice_id
        try:
            resp = httpx.post(f"{self.base_url}/tts", json=payload, timeout=120)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"Local speech engine unreachable: {exc}") from exc
        if resp.status_code != 200:
            raise RuntimeError(f"Local speech engine TTS failed: HTTP {resp.status_code}")
        content_type = (resp.headers.get("content-type") or "").split(";")[0].strip()
        if content_type.startswith("audio/"):
            return resp.content, content_type or "audio/wav"
        try:
            data = resp.json()
        except ValueError as exc:
            raise RuntimeError(
                "Local speech engine returned neither audio nor JSON for TTS"
            ) from exc
        if isinstance(data, dict) and data.get("audio_base64"):
            try:
                audio = base64.b64decode(str(data["audio_base64"]))
            except (ValueError, TypeError) as exc:
                raise RuntimeError("Local speech engine returned invalid base64 audio") from exc
            return audio, str(data.get("mime") or "audio/wav")
        raise RuntimeError("Local speech engine returned no audio for TTS")

    def list_voices(self) -> list:
        """Voices the engine reports, or [] when it reports none."""
        # Lazy: avoids a voice.engines <-> voice_engine import cycle
        # (engines.py imports this module at top level).
        from .voice.engines import VoiceInfo  # noqa: PLC0415

        if not self.base_url:
            return []
        try:
            resp = httpx.get(f"{self.base_url}/voices", timeout=15)
            if resp.status_code != 200:
                return []
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            logger.debug("local speech engine voices list failed: %s", exc)
            return []
        items = data.get("voices") if isinstance(data, dict) else data
        if not isinstance(items, list):
            return []
        voices = []
        for item in items:
            if not isinstance(item, dict):
                continue
            voice_id = str(item.get("id") or item.get("voice_id") or item.get("name") or "")
            if not voice_id:
                continue
            voices.append(
                VoiceInfo(
                    id=voice_id,
                    name=str(item.get("name") or voice_id),
                    engine="local-speech",
                    language=str(item.get("language", "en")),
                )
            )
        return voices

    def transcribe(self, audio: bytes, filename: str = "audio.webm",
                   translate_to_english: bool = False) -> str:
        text, _language = self.transcribe_with_language(
            audio, filename, translate_to_english=translate_to_english)
        return text

    def transcribe_with_language(
        self, audio: bytes, filename: str = "audio.webm",
        translate_to_english: bool = False,
    ) -> tuple[str, str | None]:
        """Audio -> (transcript, None): the contract carries no language."""
        if not self.base_url:
            raise RuntimeError("No local speech engine configured")
        try:
            resp = httpx.post(
                f"{self.base_url}/stt",
                files={"file": (filename, audio)},
                # P51-B: ask the local engine for an English prompt
                # (Whisper translate task); engines that ignore the
                # fields still return their transcript, never lost.
                data={"translate_to_english": str(translate_to_english).lower(),
                      "task": "translate" if translate_to_english
                      else "transcribe"},
                timeout=180,
            )
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"Local speech engine unreachable: {exc}") from exc
        if resp.status_code != 200:
            raise RuntimeError(f"Local speech engine STT failed: HTTP {resp.status_code}")
        content_type = (resp.headers.get("content-type") or "").split(";")[0].strip()
        if content_type == "text/plain":
            return resp.text.strip(), None
        try:
            data = resp.json()
        except ValueError as exc:
            raise RuntimeError(
                "Local speech engine returned neither JSON nor text for STT"
            ) from exc
        if isinstance(data, dict) and "text" in data:
            return str(data.get("text") or "").strip(), data.get("language") or None
        raise RuntimeError("Local speech engine returned no transcript for STT")


def resolve_local_engine(base_url: str | None = None) -> LocalSpeechEngine | None:
    """Build (cached per base URL) the local engine, or None.

    Returns None when no base URL is configured, and an engine whose
    ``is_available()`` is False when the configured engine does not
    answer — callers must check availability; a returned engine is
    never a promise that the server is up.
    """
    base = normalize_base_url(base_url) or configured_base_url()
    if base is None:
        return None
    engine = _engine_cache.pop(base, None)
    if engine is None:
        engine = LocalSpeechEngine(base)
    _engine_cache[base] = engine  # refresh LRU recency
    # FIX17-SPEED: bounded — one engine per distinct base URL ever
    # configured otherwise accumulated for the process life. An
    # evicted engine is rebuilt identically on next resolve.
    while len(_engine_cache) > _ENGINE_CACHE_MAX:
        _engine_cache.pop(next(iter(_engine_cache)))
    return engine


def reset_local_engine_for_testing() -> None:
    """Clear the engine cache and the request override (tests only)."""
    _engine_cache.clear()
    _request_base_url.set(None)


__all__ = [
    "LocalSpeechEngine",
    "configured_base_url",
    "detect_engine",
    "get_request_base_url",
    "is_local_url",
    "normalize_base_url",
    "reset_local_engine_for_testing",
    "reset_request_base_url",
    "resolve_local_engine",
    "set_request_base_url",
]
