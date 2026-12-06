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
"""
from __future__ import annotations

import base64
import uuid

from fastapi import Depends, Form, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..document_capability import DocumentCapabilityError
from ..document_capability import summarize as summarize_transcript
from ..feature_flags import is_enabled
from ..database import get_db
from ..tools.executor import executor
from ..tools.schemas import ToolCall
from ..voice import (
    VoiceError,
    detect_audio_language,
    detect_voice_activity,
    list_voices,
    synthesize,
    transcribe,
    voice_status,
)
from .common import router


def _require_voice() -> None:
    if not is_enabled("voice"):
        raise HTTPException(status_code=404, detail="Voice is not enabled")


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    voice: str | None = None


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
    try:
        audio, mime = synthesize(payload.text, payload.voice)
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    from ..analytics import events as _ae, optional_user_id, record_event as _record

    await _record(db, await optional_user_id(request, db), _ae.VOICE_TTS, {})
    return Response(content=audio, media_type=mime)


@router.post("/voice/stt")
async def speech_to_text(
    request: Request,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
):
    """Transcribe an uploaded audio clip (webm/wav/mp3/ogg/m4a)."""
    _require_voice()
    filename = (file.filename or "audio.webm").rsplit("/", 1)[-1]
    limit = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail="Audio file exceeds size limit")
    if not data:
        raise HTTPException(status_code=400, detail="Empty audio file")
    try:
        text = await run_in_threadpool(transcribe, data, filename)
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    from ..analytics import events as _ae, optional_user_id, record_event as _record

    await _record(db, await optional_user_id(request, db), _ae.VOICE_STT, {})
    return {"text": text}


async def _read_audio_upload(file: UploadFile) -> bytes:
    """Bounded audio upload read shared by the voice-cluster routes."""
    limit = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail="Audio file exceeds size limit")
    if not data:
        raise HTTPException(status_code=400, detail="Empty audio file")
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
        raise HTTPException(status_code=422, detail=str(exc)) from exc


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
    file: UploadFile,
    style: str = Form("medium"),
    format: str = Form("paragraph"),
):
    """Summarize a recording (SG-0683, D-VOICE2-2).

    Staged transcription through the existing STT engine, then the
    deterministic extractive summarizer over the transcript. The summary
    sentences come verbatim from the transcript; a live-model narrative
    is out of scope (BLOCKED on a live model) and is never claimed here.
    """
    _require_voice()
    data = await _read_audio_upload(file)
    filename = (file.filename or "audio.webm").rsplit("/", 1)[-1]
    try:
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
async def detect_recording_language(file: UploadFile):
    """Detect the language of a spoken recording (SG-0684, D-VOICE2-3).

    Engine-reported language first, local stopword detector over the
    transcript second, ``language: null, source: "unknown"`` when
    neither can say. Never read from the filename or MIME type.
    """
    _require_voice()
    data = await _read_audio_upload(file)
    filename = (file.filename or "audio.webm").rsplit("/", 1)[-1]
    try:
        return await run_in_threadpool(detect_audio_language, data, filename)
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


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
async def voice_ask(
    file: UploadFile,
    tool: str = Form("web_search"),
    speak: bool = Form(True),
    max_results: int = Form(5),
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
            detail=f"Voice can only run read-only tools: {', '.join(_VOICE_ASK_TOOLS)}.",
        )
    if not 1 <= max_results <= 10:
        raise HTTPException(status_code=422, detail="max_results must be 1-10.")
    data = await _read_audio_upload(file)
    filename = (file.filename or "audio.webm").rsplit("/", 1)[-1]
    try:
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
            audio, audio_mime = synthesize(answer)
        except VoiceError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        audio_b64 = base64.b64encode(audio).decode("ascii")
    return {
        "transcript": transcript,
        "tool": tool,
        "tool_result": result.data if result.data is not None else result.content,
        "answer_text": answer,
        "audio_base64": audio_b64,
        "audio_mime": audio_mime,
    }
