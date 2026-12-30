"""
backend.voice — local-first text-to-speech and speech-to-text.

Engines are pluggable and optional (kokoro, faster-whisper, any
OpenAI-compatible audio server such as a local the voice studio backend).
Nothing here is imported at app startup cost: engines load lazily on
first use, and every failure degrades to "engine unavailable".
"""
from __future__ import annotations

from .engines import EngineStatus, VoiceInfo
from .langdetect import detect_language
from .service import (
    VoiceError,
    describe_recipient,
    detect_audio_language,
    list_voices,
    reset_voice_for_testing,
    synthesize,
    synthesize_chunked,
    tts_speed_supported,
    transcribe,
    transcribe_dictation,
    transcribe_segments,
    transcribe_with_language,
    voice_status,
)
from .vad import detect_voice_activity


def register_voice_extension() -> bool:
    """Project voice into the unified extension registry (best-effort)."""
    try:
        from ..extensions import ExtensionKind, ExtensionManifest, extensions
    except ImportError:
        return False
    extensions.register(
        ExtensionManifest(
            name="capability:voice",
            version="1.0.0",
            kind=ExtensionKind.CAPABILITY,
            description=(
                "Local-first voice I/O: text-to-speech (kokoro / OpenAI-compat) "
                "and speech-to-text (faster-whisper / OpenAI-compat)."
            ),
            enabled_by_default=True,
        )
    )
    return True


__all__ = [
    "EngineStatus",
    "VoiceError",
    "VoiceInfo",
    "describe_recipient",
    "detect_audio_language",
    "detect_language",
    "detect_voice_activity",
    "list_voices",
    "register_voice_extension",
    "reset_voice_for_testing",
    "synthesize",
    "synthesize_chunked",
    "tts_speed_supported",
    "transcribe",
    "transcribe_dictation",
    "transcribe_segments",
    "transcribe_with_language",
    "voice_status",
]
