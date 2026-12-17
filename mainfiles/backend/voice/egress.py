"""backend.voice.egress — P48-WAKE per-mode egress table (REQ-L-07).

One plain, truthful answer to "what leaves this computer?" for
every chat/voice mode. Rows are built from the code that actually
sends: provider registry local flags, voice engine resolution
(``describe_recipient`` — the same selection synthesize/transcribe
use), the local-engine URL rule (loopback/private only), and the
browser-voice lanes in the frontend controller. Where Sangam
cannot know (a local gateway's own routing, a browser vendor's
speech service), the row says so instead of promising.

Nothing here probes the network or reads a key. Hostnames of
configured voice servers are shown because the owner configured
them; API keys never appear.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse


def _voice_server_row() -> dict[str, Any]:
    from backend.config import settings  # noqa: PLC0415 — lazy: live config at call time
    from backend.voice_engine import is_local_url  # noqa: PLC0415 — lazy: live config at call time

    base = (settings.VOICE_OPENAI_BASE_URL or "").strip()
    if not base:
        current = ("No OpenAI-compatible voice server is "
                   "configured right now.")
        leaves = "conditional"
    elif is_local_url(base):
        current = (f"Configured voice server host "
                   f"{urlparse(base).hostname} is a local/private "
                   "address, so audio and reply text stay on "
                   "this computer or your private network.")
        leaves = "local"
    else:
        current = (f"Configured voice server host "
                   f"{urlparse(base).hostname} is NOT local: "
                   "recorded audio (speech-to-text) and reply "
                   "text (text-to-speech) are sent to it.")
        leaves = "leaves"
    return {
        "mode": "Voice server (OpenAI-compatible)",
        "leaves": leaves,
        "what": ("Your recorded audio for transcription, and "
                 "the reply text for speaking, plus the voice "
                 "server key if one is set."),
        "to": "The voice server address configured by the operator.",
        "current": current,
        "offline_alternative": (
            "Use the local engines (faster-whisper + kokoro) or "
            "a local speech engine instead."),
    }


def _current_engines() -> dict[str, Any]:
    from .service import describe_recipient  # noqa: PLC0415 — lazy: live config at call time

    return {"tts": describe_recipient("tts"),
            "stt": describe_recipient("stt")}


def egress_table() -> dict[str, Any]:
    """The per-mode table + the engines resolved right now."""
    from backend.config import settings  # noqa: PLC0415 — lazy: live config at call time
    from backend.voice_engine import configured_base_url  # noqa: PLC0415 — lazy: live config at call time

    local_engine = configured_base_url()
    from backend.voice_engine import is_local_url  # noqa: PLC0415

    ollama_base = (settings.OLLAMA_BASE_URL or "").strip()
    ollama_local = bool(ollama_base) and is_local_url(ollama_base)
    try:
        from backend.gateway_config import get_endpoint  # noqa: PLC0415 — lazy: live config at call time

        gateway_base = get_endpoint()
    except Exception:  # noqa: BLE001 — table must never fail
        gateway_base = ""
    gateway_local = bool(gateway_base) and is_local_url(gateway_base)
    rows: list[dict[str, Any]] = [
        {
            "mode": "Instant commands (no model)",
            "leaves": "stays",
            "what": ("Nothing. Open/time/date/calculate run on "
                     "this computer; notes and reminders are "
                     "saved in Sangam's own database here; "
                     "“what needs me” reads that database."),
            "to": "Nowhere.",
            "current": "Always available, online or offline.",
            "offline_alternative": "This is the offline floor.",
        },
        {
            "mode": "Chat with a local model (Ollama)",
            "leaves": "stays" if ollama_local else "leaves",
            "what": ("Your message, the conversation context "
                     "Sangam sends with it, and tool results go "
                     "to the local model address on this "
                     "computer (Ollama, localhost)."),
            "to": "This computer only.",
            "current": (
                "Configured Ollama address is local. True while "
                "the selected model is a local one; Auto may "
                "fall back between providers and announces when "
                "it does." if ollama_local else
                f"Configured Ollama address host "
                f"{urlparse(ollama_base).hostname} is NOT local, "
                "so messages go to that address."),
            "offline_alternative": "This is a fully offline brain.",
        },
        {
            "mode": "Chat through a local gateway",
            "leaves": "conditional",
            "what": ("Your message and context go to the gateway "
                     "endpoint you configured. What the gateway "
                     "does next — including sending to a cloud "
                     "provider with its own keys — is the "
                     "gateway's configuration, which Sangam "
                     "cannot see or promise."),
            "to": "The configured gateway first; beyond that, unknown.",
            "current": (
                "Configured gateway address is local, and Sangam "
                "marks the gateway provider local for that "
                "reason; that is not a promise the words stay."
                if gateway_local else
                f"Configured gateway host "
                f"{urlparse(gateway_base).hostname} is NOT local, "
                "so messages leave this computer to reach it, "
                "before any onward routing."),
            "offline_alternative": (
                "Pick Ollama directly for a promise Sangam can "
                "keep."),
        },
        {
            "mode": "Chat with a cloud provider",
            "leaves": "leaves",
            "what": ("Your message, conversation context, any "
                     "attachments you include, and tool results "
                     "the model asked for. Your provider key is "
                     "sent to that provider to authenticate."),
            "to": "The provider you selected (for example "
                  "OpenAI, Anthropic, Gemini, NVIDIA NIM).",
            "current": ("Only when a cloud model is selected or "
                        "Auto chooses one; the model name is "
                        "shown in the composer."),
            "offline_alternative": (
                "Switch to the local model, or use instant "
                "commands and the non-AI surfaces."),
        },
        {
            "mode": "Voice with local engines "
                    "(faster-whisper + kokoro)",
            "leaves": "stays",
            "what": ("Recorded audio goes to Sangam on this "
                     "computer and is transcribed here; the "
                     "reply text is spoken here. The transcript "
                     "then follows the chat row for whichever "
                     "model you selected."),
            "to": "This computer (plus your chosen model row).",
            "current": ("First use of each engine downloads its "
                        "model files (faster-whisper tiny about "
                        "75 MB, kokoro about 300 MB); after that, "
                        "no network is needed for the voice "
                        "engines themselves."),
            "offline_alternative": "This is the offline voice path.",
        },
        _voice_server_row(),
        {
            "mode": "Local speech engine (your own service)",
            "leaves": "local",
            "what": ("Recorded audio and reply text go to the "
                     "engine address in Voice settings. Sangam "
                     "only accepts loopback/private addresses "
                     "for it and refuses public ones."),
            "to": "That local/private address only.",
            "current": (
                f"Configured at {local_engine}." if local_engine
                else "No local speech engine is configured."),
            "offline_alternative": (
                "Already local; keep the address on this "
                "computer for the strongest promise."),
        },
        {
            "mode": "Browser voice typing",
            "leaves": "conditional",
            "what": ("Your voice while dictating. Sangam does "
                     "not send this audio, but the browser's "
                     "speech recognition may process it with "
                     "the browser vendor's service — that is "
                     "the browser's behaviour, not Sangam's."),
            "to": "Possibly the browser vendor.",
            "current": ("Used only when no server speech-to-text "
                        "engine exists AND you turned Browser "
                        "voice typing on. It is never enabled "
                        "silently."),
            "offline_alternative": (
                "Install faster-whisper, or turn Browser voice "
                "typing off."),
        },
        {
            "mode": "Browser read-aloud (fallback)",
            "leaves": "conditional",
            "what": ("The reply text is handed to the browser / "
                     "operating-system voice. Sangam does not "
                     "send it anywhere; some browser voices are "
                     "network voices, which Sangam cannot "
                     "detect reliably."),
            "to": "The browser/OS voice; possibly its vendor.",
            "current": ("Only when the server text-to-speech "
                        "engine is unavailable."),
            "offline_alternative": (
                "Install kokoro so speaking stays in Sangam."),
        },
        {
            "mode": "Web search tool",
            "leaves": "leaves",
            "what": "The search query the model writes.",
            "to": ("The configured search provider "
                   "(DuckDuckGo by default, or your configured "
                   "provider / self-hosted SearXNG)."),
            "current": ("Only when a turn actually uses web "
                        "search; instant commands never do."),
            "offline_alternative": (
                "Turn web search off for the turn."),
        },
        {
            "mode": "Phone pairing (LAN mode)",
            "leaves": "local",
            "what": ("Whatever you do in Sangam on the phone "
                     "travels over your local network to this "
                     "computer. It does not go to the internet "
                     "by itself; the rows above still apply to "
                     "the model and voice choices."),
            "to": "This computer, over your local network.",
            "current": ("Only while LAN mode is on and a device "
                        "is paired; you can revoke pairing in "
                        "Settings."),
            "offline_alternative": (
                "Turn LAN mode off to keep Sangam on this "
                "computer only."),
        },
        {
            "mode": "Wake word",
            "leaves": "stays",
            "what": ("Nothing — there is no wake word yet and "
                     "Sangam is not always listening. The "
                     "detector was proven in the lab on sample "
                     "audio (P49-WAKE) and runs on this computer "
                     "only, but it is not connected to a "
                     "microphone. The microphone is on only "
                     "while you dictate, and briefly at low "
                     "level while Sangam speaks in a voice "
                     "session so you can interrupt; that level "
                     "check never records or sends audio."),
            "to": "Nowhere.",
            "current": ("Not available; push-to-talk instead. "
                        "If it ever ships, audio is checked on "
                        "this computer only and never recorded "
                        "or sent before the phrase."),
            "offline_alternative": "Push-to-talk is the path today.",
        },
    ]
    return {
        "rows": rows,
        "current_voice_engines": _current_engines(),
        "voice_feature_enabled": bool(settings.FEATURE_VOICE),
        "note": (
            "“Stays” means Sangam sends it nowhere beyond this "
            "computer. “Conditional” means Sangam cannot promise "
            "because another program (browser, gateway) decides. "
            "Keys are never shown here."),
    }
