"""
api_routes/voice_routes.py — text-to-speech and speech-to-text API.

Gated end-to-end by FEATURE_VOICE (the frontend hides voice UI when off).
Engines are optional: with no TTS/STT engine installed the endpoints answer
503 with an actionable message instead of failing.

Voice cluster batch (SG-0678/SG-0683/SG-0684/SG-0685, D-VOICE2-1–D-VOICE2-4):
``/voice/vad`` (deterministic local energy segmentation, no engine needed),
``/voice/summarize`` + ``/voice/summarize-text`` (staged transcription +
deterministic extractive summary), ``/voice/detect-language`` (engine
language first, local stopword detector second, never file metadata),
``/voice/ask`` (voice -> transcript -> shared ToolExecutor, read-only
tools only, answer spoken back via TTS). Real-time two-way conversation
(SG-0676) is NOT here: it needs a live real-time voice engine, which does
not exist in this environment — see D-VOICE2-5.

P47-VOICE: the voice conversation is the chat pipeline spoken aloud
(same registry/tools/approval gate — see ``backend.voice.session``).
``GET /voice/manifest`` reports that parity honestly, and
``POST /voice/approval-decision`` lets a clear spoken yes/no decide an
ordinary pending approval while sensitive ones still need a tap on
the on-screen card. Wake word and live speech-to-speech are recorded
as not available, never faked (SG-0676 stays Partial).

P48-WAKE: ``POST /voice/instant-command`` runs deterministic
no-model commands (open surface, time/date, what needs me, note,
reminder, calculate, spoken-replies on/off, stop, honest wake-word
answer) for typed and spoken turns alike — deliberately not gated
by FEATURE_VOICE, because the no-model floor must work when voice
is off too (the /voice prefix is this module's lazy-route prefix). ``GET /voice/egress`` serves the per-mode egress table
(what leaves this computer, built from live engine/provider
configuration). Wake word remains not available, never faked.

P3-9: a local speech engine (VoiceStudio local-API shape — the engine is
a separate local service, never vendored) can be configured per account
via the ``voiceEngineBaseUrl`` setting (existing per-account settings
store, no new table). ``GET /voice/engine`` reports its detection
status; ``POST /voice/engine/test`` probes a candidate base URL
(loopback/private hosts only). TTS/STT routes activate the caller's
own base URL for that request only, via the voice_engine request
override — never shared across accounts, never persisted server-side
beyond the user's own settings blob.
"""

from __future__ import annotations

import base64
import contextlib
import json
import uuid

from backend.analytics import optional_user_id
from backend.artifact_recipe import build_audio_recipe
from backend.auth import get_current_user
from backend.models import UserPreference
from backend.voice_engine import (
    detect_engine,
    is_local_url,
    normalize_base_url,
    reset_request_base_url,
    set_request_base_url,
)
from fastapi import Depends, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..config import settings
from ..database import get_db
from ..document_capability import DocumentCapabilityError
from ..document_capability import summarize as summarize_transcript
from ..feature_flags import is_enabled
from ..tools.executor import executor
from ..tools.schemas import ToolCall
from ..voice import (
    VoiceError,
    tts_speed_supported,
    detect_audio_language,
    detect_voice_activity,
    list_voices,
    synthesize,
    transcribe,
    transcribe_dictation,
    voice_status,
)
from .common import router


def _require_voice() -> None:
    if not is_enabled("voice"):
        raise HTTPException(status_code=404, detail="Voice is turned off in this Sangam. Turn on Voice in Settings, then try again. Nothing was recorded or spoken.")


async def _user_local_engine_base_url(db: AsyncSession, user_id: str | None) -> str | None:
    """The caller's own local-engine base URL from their settings blob.

    Returns None when unset, malformed, or not a local (loopback /
    private) URL — a per-account URL that is not local is ignored,
    never probed or called (D-P39-5). Never raises: settings the
    server cannot read simply mean "no per-account engine".
    """
    if not user_id:
        return None
    try:
        pref = await db.get(UserPreference, user_id)
        if not pref or not pref.settings_json:
            return None
        stored = json.loads(pref.settings_json)
        if not isinstance(stored, dict):
            return None
        base = normalize_base_url(stored.get("voiceEngineBaseUrl"))
        return base if base and is_local_url(base) else None
    except Exception:  # noqa: BLE001 — unreadable settings = no engine
        return None


@contextlib.asynccontextmanager
async def _local_engine_scope(request: Request, db: AsyncSession):
    """Activate the caller's local engine for one request only.

    The override is a contextvar: it is set from the authenticated
    user's settings blob, used by the service's engine resolution,
    and reset when the request ends, so one account's engine URL can
    never leak into another account's TTS/STT.
    """
    token = None
    try:
        user_id = await optional_user_id(request, db)
        base = await _user_local_engine_base_url(db, user_id)
        if base:
            token = set_request_base_url(base)
        yield
    finally:
        if token is not None:
            reset_request_base_url(token)


class EngineTestIn(BaseModel):
    base_url: str = Field(min_length=1, max_length=2048)


@router.get("/voice/engine")
async def get_voice_engine(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Local speech engine status for the caller's configuration.

    Per-account ``voiceEngineBaseUrl`` wins over the operator env var
    ``VOICE_LOCAL_ENGINE_URL``. ``reachable`` is a live probe result —
    False with an explanatory detail when nothing is configured or
    the engine does not answer; never a faked "available".
    """
    _require_voice()
    base = await _user_local_engine_base_url(db, user.id)
    if base is not None:
        result = await run_in_threadpool(detect_engine, base)
        return {"configured": True, "source": "settings", **result}
    env_base = normalize_base_url(settings.VOICE_LOCAL_ENGINE_URL)
    if env_base is None:
        return {
            "base_url": None,
            "configured": False,
            "source": None,
            "reachable": False,
            "name": None,
            "version": None,
            "detail": "No local speech engine configured.",
        }
    result = await run_in_threadpool(detect_engine, env_base)
    return {"configured": True, "source": "environment", **result}


@router.post("/voice/engine/test")
async def test_voice_engine(payload: EngineTestIn, user=Depends(get_current_user)):
    """Test connection to a candidate local speech engine base URL.

    Probes only loopback/private hosts (422 otherwise): a local
    speech engine is a localhost service, and this endpoint must not
    become a prober for arbitrary hosts. Does not save anything —
    saving is the ``voiceEngineBaseUrl`` setting via /user/settings.
    """
    _require_voice()
    base = normalize_base_url(payload.base_url)
    if base is None:
        raise HTTPException(status_code=422, detail="That speech-engine address could not be read. Paste the full address your local speech engine gave you, then try again. Nothing was saved.")
    if not is_local_url(base):
        raise HTTPException(
            status_code=422,
            detail="Only a speech engine on this computer or your own network can be tested here. Check the address, then try again. Nothing was saved.",
        )
    result = await run_in_threadpool(detect_engine, base)
    return {"configured": True, "source": "test", **result}


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    voice: str | None = None
    # P3-76 (D-P3-76-3): save=true persists the audio as a media
    # attachment carrying its kind="audio" recipe; default keeps the
    # bare-bytes playback response unchanged.
    save: StrictBool = False  # FIX48-B
    # P8-MEDIA-1: server-side speech speed (0.5-2.0). Sent only to
    # engines that accept it; the response header says whether it
    # applied, so the UI never claims a speed the engine ignored.
    speed: float | None = Field(default=None, ge=0.5, le=2.0)


@router.get("/voice/status")
async def get_voice_status():
    """Engine availability: which TTS/STT engines are usable right now."""
    _require_voice()
    return voice_status()


@router.get("/voice/voices")
async def get_voices():
    """Voices offered by the active TTS engine (empty when none)."""
    _require_voice()
    return [
        {"id": v.id, "name": v.name, "engine": v.engine, "language": v.language}
        for v in list_voices()
    ]


@router.post("/voice/tts")
async def text_to_speech(
    payload: TTSIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Synthesize speech; returns audio/wav bytes for immediate playback."""
    _require_voice()
    # P51B19-B: blank text is the person's input to fix (422,
    # like blank image prompt / empty summary), not a missing
    # engine (503) — the engine state is checked after.
    if not (payload.text or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Nothing to speak: write something first.")
    try:
        async with _local_engine_scope(request, db):
            speed_applied = bool(payload.speed and payload.speed != 1.0
                                 and tts_speed_supported())
            # FIX4-CHAT-VOICE: synthesize is synchronous engine work;
            # inline it stalled the event loop (every chat stream and
            # heartbeat) for the whole synthesis. STT already runs in
            # the threadpool; TTS now matches.
            audio, mime = await run_in_threadpool(
                lambda: synthesize(payload.text, payload.voice,
                                   speed=payload.speed))
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    from ..analytics import events as _ae, optional_user_id, record_event as _record

    user_id = await optional_user_id(request, db)
    await _record(db, user_id, _ae.VOICE_TTS, {})
    # P7-3 ledger: engine price is not reported to Sangam — unknown.
    from backend.budgets import record_usage as _record_usage

    await _record_usage(
        db, user_id, modality="voice_tts", provider="voice",
        input_tokens=max(1, len(payload.text) // 4),
        estimated_cost_usd=None)
    if payload.save:
        from .media_routes import save_media_file  # noqa: PLC0415 — lazy: media routes import the voice stack

        ext = "wav" if "wav" in mime else mime.rsplit("/", 1)[-1] or "wav"
        attachment = save_media_file(
            audio, f"speech.{ext}", mime, owner_id=user_id,
            recipe=build_audio_recipe(payload.text, voice=payload.voice,
                                      engine="tts"))
        return {"audio": attachment.model_dump(mode="json"),
                "recipe": attachment.recipe.model_dump(mode="json")
                if attachment.recipe else None}
    return Response(content=audio, media_type=mime, headers={
        "X-Voice-Speed-Applied": "true" if speed_applied else "false"})


@router.post("/voice/stt")
async def speech_to_text(  # noqa: PLR0912, PLR0915 — one branch per plain refusal
    request: Request,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
    language: str | None = Form(default=None),
    cleanup: bool = Form(default=False),
    custom_words: str | None = Form(default=None),
    translate_to_english: bool = Form(default=False),
):
    """Transcribe an uploaded audio clip (webm/wav/mp3/ogg/m4a).

    P16-REF2: optional dictation cleanup (spoken punctuation, filler
    removal) and your-words replacements, deterministic on this
    computer. The raw transcript rides along when cleanup changes
    anything, so nothing is hidden.

    P51-C voice-note dictation: translate_to_english asks the speech
    engine itself to turn Hindi/Hinglish speech into clean English
    prompt text (editable in the composer before sending). Engines
    that cannot translate return the words as heard plus a plain
    translation_note — never an invented translation."""
    _require_voice()
    filename = (file.filename or "audio.webm").rsplit("/", 1)[-1]
    refusal = _audio_kind_refusal(filename)
    if refusal is not None:
        raise HTTPException(status_code=422, detail=refusal)
    limit = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"This recording is too large (over {settings.MAX_UPLOAD_SIZE_MB} MB). Record a shorter one, then try again. Nothing was saved.")
    if not data:
        raise HTTPException(status_code=400, detail="That recording is empty, so there is nothing to hear. Record it again, then try once more. Nothing was saved.")
    # P8-MEDIA-1: optional ISO language hint ("en", "hi", ...);
    # empty/"auto" means detect. Anything else is a plain 422.
    hint = (language or "").strip().lower()
    if hint in ("", "auto"):
        hint = None
    elif not (2 <= len(hint) <= 5 and hint.replace("-", "").isalpha()):
        raise HTTPException(status_code=422,
                            detail="That language choice could not be read. Choose a language like English or Hindi, or leave it on automatic, then try again. Nothing was saved.")
    # FIX7-CHAT: validate your-words BEFORE transcribing — parsing
    # after threw the finished transcript away with a 422.
    words = {}
    if cleanup or custom_words:
        from ..voice.dictation_cleanup import parse_custom_words

        try:
            words = parse_custom_words(custom_words)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    damage = await _damaged_recording_refusal(data, filename)
    if damage is not None:
        raise HTTPException(status_code=422, detail=damage)
    try:
        async with _local_engine_scope(request, db):
            heard = await run_in_threadpool(
                lambda: transcribe_dictation(
                    data, filename, language=hint,
                    translate_to_english=translate_to_english))
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    text = heard["text"]
    from ..analytics import events as _ae, optional_user_id, record_event as _record

    _uid = await optional_user_id(request, db)
    await _record(db, _uid, _ae.VOICE_STT, {})
    from backend.budgets import record_usage as _record_usage

    await _record_usage(
        db, _uid, modality="voice_stt", provider="voice",
        estimated_cost_usd=None)
    out = {"text": text, **({"language_hint": hint} if hint else {})}
    if translate_to_english:
        # P51B2-A: only claim an English prompt when it really is
        # one — translated, or already heard as English.
        out["english_prompt"] = bool(
            heard["translated"] or heard["language"] == "en")
        out["translated"] = heard["translated"]
        out["language"] = heard["language"]
        if heard["translation_note"]:
            out["translation_note"] = heard["translation_note"]
    if cleanup or custom_words:
        from ..voice.dictation_cleanup import clean_dictation

        cleaned = clean_dictation(text, custom_words=words)
        out["text"] = cleaned["text"]
        if cleaned["changed"]:
            out["raw_text"] = cleaned["raw_text"]
    return out


@router.post("/voice/notes", status_code=201)
async def create_voice_note(
    request: Request,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
    language: str | None = Form(default=None),
    user=Depends(get_current_user),
):
    """P8-MEDIA-1 voice note: keep the recording as your own media,
    with its transcript when an STT engine is available.

    Unlike the notetaker lane (audio deleted, text only), a voice
    note keeps the audio. When no STT engine exists the note is
    still saved and ``transcript`` is honestly null with the reason
    — never an invented transcript.
    """
    _require_voice()
    filename = (file.filename or "voice-note.webm").rsplit("/", 1)[-1]
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    mime_by_ext = {"webm": "audio/webm", "wav": "audio/wav",
                   "mp3": "audio/mpeg", "ogg": "audio/ogg",
                   "m4a": "audio/mp4"}
    if ext not in mime_by_ext:
        raise HTTPException(
            status_code=422,
            detail="That kind of file cannot be kept as a voice note. Choose a recording (webm, wav, mp3, ogg or m4a), then try again. Nothing was saved.")
    # FIX15-BACKEND: validate the language hint exactly like STT,
    # and BEFORE saving — an invalid hint used to save the note
    # anyway and pass the junk value to the engine.
    hint = (language or "").strip().lower()
    if hint in ("", "auto"):
        hint = None
    elif not (2 <= len(hint) <= 5 and hint.replace("-", "").isalpha()):
        raise HTTPException(
            status_code=422,
            detail="That language choice could not be read. Choose a language like English or Hindi, or leave it on automatic, then try again. Nothing was saved.")
    data = await _read_audio_upload(file)
    # P51B118-F re-probe: a garbage file renamed .mp3 was kept
    # as a voice note with success (201) and then failed in
    # every player — the exact defect media import/upload
    # already refuse (P51B108-F/P51B109-F). A kept recording
    # gets the same container check before anything is saved.
    from .media_routes import _av_damage_message, save_media_file

    damage = await run_in_threadpool(_av_damage_message, data, ext)
    if damage is not None:
        raise HTTPException(
            status_code=422, detail=damage + " Nothing was saved.")
    attachment = save_media_file(data, filename, mime_by_ext[ext],
                                 owner_id=user.id)
    transcript, note = None, None
    try:
        async with _local_engine_scope(request, db):
            transcript = await run_in_threadpool(
                lambda: transcribe(data, filename, language=hint))
    except VoiceError as exc:
        note = f"Saved without a transcript: {exc}"
    return {"media": attachment.model_dump(mode="json"),
            "transcript": transcript, "note": note}


def _audio_kind_refusal(filename: str) -> str | None:
    """Plain refusal for a file that is not a recording kind."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ("webm", "wav", "mp3", "ogg", "m4a", "flac"):
        return ("That kind of file is not a recording Sangam "
                "can hear. Choose a recording (webm, wav, mp3, "
                "ogg, m4a or flac), then try again. "
                "Nothing was saved.")
    return None


async def _damaged_recording_refusal(
        data: bytes, filename: str) -> str | None:
    """Plain refusal for a damaged/wrong-kind recording, or None.

    P51B124-F: a recording sent only to be heard (voice typing,
    summarize, detect-language, voice ask) got no content
    check — garbage renamed .mp3, a picture renamed .mp3 and
    a .txt file all reached the speech engine and answered
    with the engine state (503 "not set up") or the engine's
    own verdict, masking the damage (batch 118-F's stated
    remaining item). Kept media already refuses this at the
    door (P51B108-F/109-F/118-F); a heard recording now gets
    the same container check before any engine state.
    """
    from .media_routes import _av_damage_message  # noqa: PLC0415

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    damage = await run_in_threadpool(_av_damage_message, data, ext)
    if damage is None:
        return None
    return damage + " Nothing was transcribed."


async def _read_audio_upload(file: UploadFile) -> bytes:
    """Bounded audio upload read shared by the voice-cluster routes."""
    limit = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"This recording is too large (over {settings.MAX_UPLOAD_SIZE_MB} MB). Record a shorter one, then try again. Nothing was saved.")
    if not data:
        raise HTTPException(status_code=400, detail="That recording is empty, so there is nothing to hear. Record it again, then try once more. Nothing was saved.")
    return data


@router.post("/voice/vad")
async def voice_activity_detection(file: UploadFile):
    """Voice activity detection over a recorded WAV (SG-0678, D-VOICE2-1).

    Deterministic energy/silence segmentation — no engine, no model, no
    live anything. Non-WAV audio is a 422, never a fabricated result.
    """
    _require_voice()
    data = await _read_audio_upload(file)
    try:
        return await run_in_threadpool(detect_voice_activity, data)
    except ValueError as exc:
        # P51B118-F: the parser's own words ("file does not
        # start with RIFF id") are not a customer message.
        raise HTTPException(status_code=422, detail=(
            "That recording could not be read as a wav file. "
            "Choose the original wav recording, then try "
            "again. Nothing was saved.")) from exc


class SummarizeTextIn(BaseModel):
    transcript: str = Field(min_length=1, max_length=200000)
    style: str = "medium"
    format: str = "paragraph"


def _summarize_or_422(transcript: str, style: str, format: str) -> dict:
    try:
        return summarize_transcript(transcript, style, format)
    except DocumentCapabilityError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/voice/summarize")
async def summarize_recording(
    request: Request,
    file: UploadFile,
    style: str = Form("medium"),
    format: str = Form("paragraph"),
    db: AsyncSession = Depends(get_db),
):
    """Summarize a recording (SG-0683, D-VOICE2-2).

    Staged transcription through the existing STT engine, then the
    deterministic extractive summarizer over the transcript. The summary
    sentences come verbatim from the transcript; a live-model narrative
    is out of scope (BLOCKED on a live model) and is never claimed here.
    """
    _require_voice()
    filename = (file.filename or "audio.webm").rsplit("/", 1)[-1]
    refusal = _audio_kind_refusal(filename)
    if refusal is not None:
        raise HTTPException(status_code=422, detail=refusal)
    data = await _read_audio_upload(file)
    damage = await _damaged_recording_refusal(data, filename)
    if damage is not None:
        raise HTTPException(status_code=422, detail=damage)
    try:
        async with _local_engine_scope(request, db):
            transcript = await run_in_threadpool(transcribe, data, filename)
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    result = _summarize_or_422(transcript, style, format)
    return {"transcript": transcript, **result}


@router.post("/voice/summarize-text")
async def summarize_transcript_text(payload: SummarizeTextIn):
    """Summarize a transcript that already exists (SG-0683, D-VOICE2-2).

    Same deterministic extractive summarizer as ``/voice/summarize``,
    for recordings/meetings whose transcript comes from elsewhere.
    """
    _require_voice()
    result = _summarize_or_422(payload.transcript, payload.style, payload.format)
    return {"transcript": payload.transcript, **result}


@router.post("/voice/detect-language")
async def detect_recording_language(
    request: Request,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
):
    """Detect the language of a spoken recording (SG-0684, D-VOICE2-3).

    Engine-reported language first, local stopword detector over the
    transcript second, ``language: null, source: "unknown"`` when
    neither can say. Never read from the filename or MIME type.
    """
    _require_voice()
    filename = (file.filename or "audio.webm").rsplit("/", 1)[-1]
    refusal = _audio_kind_refusal(filename)
    if refusal is not None:
        raise HTTPException(status_code=422, detail=refusal)
    data = await _read_audio_upload(file)
    damage = await _damaged_recording_refusal(data, filename)
    if damage is not None:
        raise HTTPException(status_code=422, detail=damage)
    try:
        async with _local_engine_scope(request, db):
            return await run_in_threadpool(detect_audio_language, data, filename)
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


class InstantCommandIn(BaseModel):
    # FIX44-B: an unknown field was silently ignored
    # (a typo'd field looked like it worked) — plain 422.
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=128)
    # FO-4: the chat surface asks for the exchange to be saved as a
    # real conversation (sidebar/reload truth). Default off so other
    # callers (voice/API) never create chats as a side effect;
    # temporary chats simply do not ask.
    chat_id: str | None = Field(default=None, max_length=32)
    persist_exchange: bool = False


async def _persist_instant_exchange(db, user, result, text, chat_id):
    """Save a handled instant exchange as real chat/messages (FO-4).

    Same transaction as the command's own writes, so the exchange
    and its effect land together or not at all. A missing, locked
    or archived target chat is reported plainly (persisted: false)
    instead of silently dropping the exchange or writing elsewhere.
    """
    if not result.get("handled") or not result.get("message"):
        return {**result, "persisted": False}
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from backend.models import Chat, Message

    from .chats_routes import new_chat_uses_saved_memory, read_chat_history_revision
    from .common import visible_chat_scope

    if chat_id:
        chat = await db.scalar(select(Chat).where(
            Chat.id == chat_id, visible_chat_scope(user.id)))
        if chat is None or chat.locked or chat.archived_at is not None:
            return {**result, "persisted": False,
                    "persist_error": "That chat cannot take new messages, "
                                     "so this exchange was not saved."}
    else:
        title = " ".join(text.split())[:80] or "Instant command"
        chat = Chat(title=title, model="", owner_id=user.id,
                    use_saved_memory=await new_chat_uses_saved_memory(db, user.id))
        db.add(chat)
        await db.flush()
    now = datetime.now(UTC)
    user_msg = Message(chat_id=chat.id, role="user", content=text,
                       created_at=now)
    reply_msg = Message(
        chat_id=chat.id, role="assistant", model="instant-command",
        content=f"{result['message']}\n\n— Instant command, no model used.",
        # Stamped after the user message: equal stamps ordered by
        # random id on reload and could show the reply first.
        created_at=now + timedelta(milliseconds=1))
    db.add_all([user_msg, reply_msg])
    chat.updated_at = now
    await db.flush()
    return {**result, "persisted": True, "chat_id": chat.id,
            "message_ids": [user_msg.id, reply_msg.id],
            "history_revision": await read_chat_history_revision(db, chat.id)}


@router.post("/voice/instant-command")
async def instant_command(
    payload: InstantCommandIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Run one deterministic no-model command (P48-WAKE, REQ-L-05).

    ``handled: false`` means the text is not an instant command
    and the caller should send it through the normal chat
    pipeline. No model is called either way; note/reminder
    writes are owner-scoped and committed here.
    """
    from backend.instant_commands import (  # noqa: PLC0415 — deferred, house shape
        parse_instant_command,
        run_instant_command,
    )

    # P51-AUTO-AGENT: note/reminder/timer are creates — one
    # intent per command, so a lost response or double-send
    # cannot duplicate the row. Declined and non-write commands
    # keep the legacy shape and burn no intent; the parse is
    # pure and pre-claim. Exact title/message ride shown_once;
    # the stored replay is secret-scrubbed. No model is called,
    # so no budget reservation applies.
    plan = parse_instant_command(payload.text)
    # FIX27-SEC: "undo" here deletes/restores through the undo
    # journal — the /undo surface is session-only for a PAT, and
    # this no-model door must not be the way around it. Ordinary
    # instant creates/reads stay admin-lite.
    if plan and plan["command"] == "undo":
        from ..account_security import request_is_pat

        if request_is_pat(request):
            raise HTTPException(
                status_code=403,
                detail="An API token cannot undo — the owner "
                       "must undo in a signed-in session.")
    if payload.idempotency_key and plan \
            and plan["command"] in ("note", "reminder"):
        from backend.single_call_once import (  # noqa: PLC0415
            rollback_on_error,
            run_create_once,
        )

        shown_once: dict = {}

        async def _produce():
            result = await run_instant_command(
                db, user_id=user.id, text=payload.text)
            if payload.persist_exchange:
                result = await _persist_instant_exchange(
                    db, user, result, payload.text, payload.chat_id)
            await db.commit()
            shown_once.update(result)
            return result

        return await run_create_once(
            user.id, scope=f"instant-{plan['command']}",
            label=f"instant {plan['command']}", kind="voice",
            key=payload.idempotency_key,
            produce=rollback_on_error(db, _produce),
            shown_once=shown_once, status_code=200)
    result = await run_instant_command(
        db, user_id=user.id, text=payload.text)
    if payload.persist_exchange:
        result = await _persist_instant_exchange(
            db, user, result, payload.text, payload.chat_id)
    if result.get("handled"):
        await db.commit()
    return result


@router.get("/voice/egress")
async def voice_egress(user=Depends(get_current_user)):
    """Per-mode egress table (P48-WAKE, REQ-L-07).

    What leaves this computer in each chat/voice mode, built
    from the live voice-engine resolution and configured
    endpoints — never a static promise. Authenticated because
    it names configured hosts; keys never appear.
    """
    from ..voice.egress import egress_table

    return egress_table()


@router.get("/voice/manifest")
async def voice_manifest(user=Depends(get_current_user)):
    """P47-VOICE: voice-session tool manifest + honest capabilities.

    Derived from the live registry the chat pipeline offers tools
    from, so voice and text cannot drift apart silently. The
    parity pin (tests/test_p47_voice.py) compares this against the
    chat set and the chat approval gate.
    """
    _require_voice()
    from ..tools.builtin import register_builtin_tools
    from ..tools.registry import registry as tool_registry
    from ..voice.session import session_capabilities, voice_tool_manifest

    register_builtin_tools()  # idempotent; registry is the chat source
    manifest = voice_tool_manifest(
        [t.name for t in tool_registry.get_enabled()])
    from ..voice.egress import egress_table

    return {**manifest, "capabilities": session_capabilities(),
            "engines": voice_status(), "egress": egress_table()}


class VoiceApprovalIn(BaseModel):
    approval_id: str = Field(min_length=1, max_length=128)
    transcript: str = Field(min_length=1, max_length=500)


@router.post("/voice/approval-decision")
async def voice_approval_decision(
    payload: VoiceApprovalIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Decide a pending approval by a clear spoken yes/no (P47-VOICE).

    The tool is read from the pending approval itself (tray or
    durable inbox, owner-scoped) — never trusted from the client.
    Sensitive tools (delete/publish/spend/send/activate/run code)
    and unclear speech decide nothing: the response says plainly
    that the on-screen card is needed, and the approval stays
    pending. Decisions apply exactly once, through the same
    primitives the card's Allow/Deny use.
    """
    _require_voice()
    from ..voice.session import is_sensitive_approval, parse_spoken_decision

    decision = parse_spoken_decision(payload.transcript)

    # Tray first (chat-gated calls park here), then durable inbox.
    from backend.agent_runtime.approval import CHANNEL

    tray_item = CHANNEL.get(payload.approval_id)
    if tray_item is not None and tray_item.owner_id == user.id:
        tool, source = tray_item.tool, "tray"
        args_text = tray_item.args_preview
        # RZ-E: judge the actual call — the server-built preview
        # (grant write = tap-only) and the bounded arguments.
        import json as _json

        args_text = _json.dumps({
            "args": getattr(tray_item, "args", None) or {},
            "file_change": getattr(tray_item, "file_change", None),
        }) + args_text
        if tray_item.status != "pending":
            raise HTTPException(
                status_code=409,
                detail="That approval was already decided, so it cannot be decided again. Nothing was changed.")
    else:
        from ..hooks import AgentApproval
        from ..models import AgentRun

        row = await db.get(AgentApproval, payload.approval_id)
        run = await db.get(AgentRun, row.run_id) if row and row.run_id else None
        if not row or not run or run.user_id != user.id:
            raise HTTPException(status_code=404, detail="That approval could not be found. It may already have been decided. Nothing was changed.")
        if row.status != "pending":
            raise HTTPException(
                status_code=409,
                detail="That approval was already decided, so it cannot be decided again. Nothing was changed.")
        tool, source = row.tool, "inbox"
        args_text = row.args_json or ""

    base = {"id": payload.approval_id, "tool": tool, "source": source,
            "heard": payload.transcript.strip()[:200]}
    if decision is None:
        return {**base, "applied": False, "decision": None,
                "requires_on_screen": True,
                "message": "I did not hear a clear yes or no, so "
                           "nothing was decided. Say yes or no, or "
                           "tap Allow or Deny on the card."}
    if is_sensitive_approval(tool, args_text):
        return {**base, "applied": False,
                "decision": "allow" if decision else "deny",
                "requires_on_screen": True,
                "message": "This one needs your tap on the card — "
                           "voice alone cannot decide it. Nothing "
                           "was decided yet."}
    if source == "tray":
        result = CHANNEL.decide(payload.approval_id, decision,
                                source="chat", reason="voice decision",
                                owner_id=user.id, filter_owner=True)
        if not result.get("ok"):
            raise HTTPException(status_code=409, detail=result.get("error")
                                or "That approval was already decided, so it cannot be decided again. Nothing was changed.")
        live = True
    else:
        from ..code_agent import resolve_approval
        from ..hooks import transition_approval_row

        claimed = await transition_approval_row(
            db, payload.approval_id,
            "approved" if decision else "denied", "voice decision")
        if not claimed:
            raise HTTPException(
                status_code=409,
                detail="That approval was already decided, so it cannot be decided again. Nothing was changed.")
        live = resolve_approval(payload.approval_id, decision,
                                reason="voice decision", owner_id=user.id)
    try:
        from ..run_events import publish_run_event

        publish_run_event(user.id, "approvals_changed",
                          approval_id=payload.approval_id,
                          decision="approved" if decision else "denied")
    except Exception:  # noqa: BLE001 — strip poll is the fallback
        pass
    return {**base, "applied": True,
            "decision": "allow" if decision else "deny",
            "status": "approved" if decision else "denied",
            "requires_on_screen": False, "live_run_woken": live,
            "message": "Allowed." if decision else "Denied."}


# Voice->tool allowlist (SG-0685, D-VOICE2-4): read-only tools only, so a
# spoken request can never write a file, edit code, or run bash. Each
# entry maps the transcript to that tool's arguments.
_VOICE_ASK_TOOLS = ("web_search", "calculate_arithmetic")


def _voice_ask_arguments(tool: str, transcript: str, max_results: int) -> dict:
    if tool == "web_search":
        return {"query": transcript, "max_results": max_results}
    if tool == "calculate_arithmetic":
        return {"expression": transcript}
    raise AssertionError(f"unallowlisted voice tool: {tool}")


def _compose_ask_answer(tool: str, result) -> str:
    """Render a tool result as one short spoken answer.

    Composed from the result actually returned — never invented. A tool
    error is spoken as the real error, not replaced with a plausible
    answer.
    """
    if result.is_error:
        return f"The {tool} failed: {result.error or result.content}"
    data = result.data or {}
    if tool == "web_search":
        results = [r for r in (data.get("results") or []) if isinstance(r, dict)]
        if not results:
            return "The web search returned no results."
        lines = []
        for item in results[:3]:
            title = (item.get("title") or "").strip()
            snippet = (item.get("snippet") or "").strip()
            lines.append(f"{title}: {snippet}".strip(": "))
        noun = "result" if len(results) == 1 else "results"
        answer = f"I found {len(results)} {noun}. " + " ".join(lines)
        return answer[:1000]
    if tool == "calculate_arithmetic":
        return f"The answer is {data.get('exact_result', result.content)}."
    return result.content[:1000]


@router.post("/voice/ask")
async def voice_ask(  # noqa: PLR0913, PLR0917 — request + db added in P3-9 so the caller's own local engine is activated for this request
    request: Request,
    file: UploadFile,
    tool: str = Form("web_search"),
    speak: bool = Form(True),
    max_results: int = Form(5),
    db: AsyncSession = Depends(get_db),
):
    """Ask by voice, get a tool answer spoken back (SG-0685, D-VOICE2-4).

    Voice -> transcript (staged STT) -> the named read-only tool through
    the SAME shared guarded ``ToolExecutor`` the chat/agent path uses ->
    a short answer composed from the real tool result -> spoken back
    via the existing TTS path (base64 WAV in the JSON response; pass
    ``speak=false`` for text only). No live-model reply generation is
    involved: the answer is the tool result rendered as speech.
    """
    _require_voice()
    if tool not in _VOICE_ASK_TOOLS:
        raise HTTPException(
            status_code=422,
            detail="Voice can only look things up for you here — it cannot change or delete anything. Ask a question instead, then try again.",
        )
    if not 1 <= max_results <= 10:
        raise HTTPException(status_code=422, detail="Choose between 1 and 10 results, then try again.")
    filename = (file.filename or "audio.webm").rsplit("/", 1)[-1]
    refusal = _audio_kind_refusal(filename)
    if refusal is not None:
        raise HTTPException(status_code=422, detail=refusal)
    data = await _read_audio_upload(file)
    damage = await _damaged_recording_refusal(data, filename)
    if damage is not None:
        raise HTTPException(status_code=422, detail=damage)
    try:
        async with _local_engine_scope(request, db):
            transcript = await run_in_threadpool(transcribe, data, filename)
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    call = ToolCall(
        id=uuid.uuid4().hex,
        name=tool,
        arguments=_voice_ask_arguments(tool, transcript, max_results),
    )
    result = await executor.execute(call)
    answer = _compose_ask_answer(tool, result)
    audio_b64 = None
    audio_mime = None
    if speak:
        try:
            async with _local_engine_scope(request, db):
                # FIX14-SPEED: synthesis is synchronous engine work
                # (the /voice/tts lane already threadpools it);
                # inline it stalled the loop for the whole answer.
                audio, audio_mime = await run_in_threadpool(
                    synthesize, answer)
        except VoiceError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        # FIX29-B: encode off the loop for large audio (synthesis
        # already threadpools; the encode did not).
        audio_b64 = await run_in_threadpool(
            lambda: base64.b64encode(audio).decode("ascii")) \
            if len(audio) > 262_144 else \
            base64.b64encode(audio).decode("ascii")
    return {
        "transcript": transcript,
        "tool": tool,
        "tool_result": result.data if result.data is not None else result.content,
        "answer_text": answer,
        "audio_base64": audio_b64,
        "audio_mime": audio_mime,
    }
