"""
api_routes/media_jobs_routes.py — Phase 4: media work as observable jobs.

POST /media-jobs creates a job and returns immediately (202); a
background task runs it and the job row (plus a RunStore mirror) is
the observable state. GET /media-jobs/{id} polls it.

Kinds: transcribe (audio media_id -> text), tts (text -> audio
media), dub (text + voice -> audio media, i.e. VOICING A SCRIPT —
true dubbing lives at POST /voice/dub), image (prompt -> generated
image attachments), audiobook (plan + rendered chapters),
video_frames (video media_id -> ffprobe probe + timestamped frame
inventory, frames saved as image media attachments), video_summary
(video media_id -> frame inventory + audio-track transcript +
deterministic extractive summary, timestamps on the frames),
local_edit (P16-CAPABILITY: trim/join/GIF/extract/mute/speed/shrink/
poster for video and trim/join/clean/even-volume/cut-silence/speed/
volume-fade for audio, run by the system ffmpeg on this computer —
no AI, no key, no network; see backend/local_media_edit.py),
video / music (P8-MEDIA-1: prompt -> provider-generated media via
backend/media_gen.py adapters, polled to completion; the user's
per-job provider key is held only in the background-task closure
and NEVER persisted in input_json, so a retry needs the server env
key or a fresh create — stated in the UI).

Voice cloning and FaceSwap are deliberately NOT kinds here (flagged
for the user, never silently built).
"""
import asyncio
import json
import logging
import math
import uuid
from collections import OrderedDict
from datetime import datetime, UTC

from fastapi import BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import case, desc, func, literal_column, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from backend.conditional_json import (
    conditional_json,
    light_fingerprint_etag,
    not_modified,
)
from ..contracts import RunState, plain_failure_message, run_store
from ..database import AsyncSessionLocal, get_db
from ..jsonutil import loads_or
from ..models import MediaJob
from .common import router

logger = logging.getLogger(__name__)

JOB_KINDS = {"transcribe", "tts", "dub", "image", "audiobook",
             "video_frames", "video_summary", "motion",
             "video", "music", "local_edit",
             # P16-REF2: save-from-link (external binary only) and a
             # local storyboard-to-video render. No new routes.
             "fetch_url", "storyboard_video"}
# NOTE on naming: the legacy ``dub`` kind voices a script (text -> audio).
# True dubbing (source audio -> timed segments -> fitted subtitles) is
# the separate POST /voice/dub route; it is NOT this kind, and docs/UI
# must call this kind "voice a script", never "dubbing".

#: In-process cancel flags for running media jobs (SG-0429). Starlette
#: background tasks run in-process, so a plain set is enough: the
#: cancel endpoint adds the id when the job is running, and the
#: executor checks it between units of work (pipeline stages,
#: audiobook spans) and before writing the terminal state. The flag
#: is cleared when the executor observes it; a flag that arrives in
#: the microsecond window after the executor's last check lingers,
#: but the job is terminal by then and can never re-run (approve
#: requires ``awaiting_approval``), so a stale entry is harmless —
#: but harmless entries still accumulated for the process life
#: (FIX17-SPEED). Bounded LRU now; the cap is far above any
#: plausible concurrent-job count, so eviction only ever drops
#: long-stale flags for terminal jobs.
_CANCELLED_MEDIA_JOBS: OrderedDict[str, None] = OrderedDict()
_CANCELLED_MEDIA_JOBS_MAX = 4096


def request_media_job_cancel(job_id: str) -> None:
    """Flag a running media job for cooperative stop (SG-0429)."""
    _CANCELLED_MEDIA_JOBS[job_id] = None
    _CANCELLED_MEDIA_JOBS.move_to_end(job_id)
    while len(_CANCELLED_MEDIA_JOBS) > _CANCELLED_MEDIA_JOBS_MAX:
        _CANCELLED_MEDIA_JOBS.popitem(last=False)


def is_media_job_cancelled(job_id: str) -> bool:
    return job_id in _CANCELLED_MEDIA_JOBS


def _clear_media_job_cancel(job_id: str) -> None:
    _CANCELLED_MEDIA_JOBS.pop(job_id, None)


async def _settle_media_job(db: AsyncSession, job: MediaJob, status: str,
                            result: dict, error: str | None) -> bool:
    """P41-STRESS: conditional terminal/pause write, exactly once.

    Terminal writes used to be unconditional ORM commits: a cancel
    (or a second executor) that settled the job first was clobbered
    by whichever writer committed last, and a cancel flag landing
    after the executor's last check still ended ``succeeded``.
    Now one conditional UPDATE matches only a still-``running``
    job, and the cancel flag is re-checked at settle time — a
    flagged job settles ``cancelled`` whatever the executor
    concluded (completed work stays in ``result``, D-R4). Returns
    True when this writer won; the loser leaves the winner's
    state untouched.
    """
    if status != "cancelled" and is_media_job_cancelled(job.id):
        status, error = "cancelled", None
    settled = await db.execute(
        update(MediaJob)
        .where(MediaJob.id == job.id, MediaJob.status == "running")
        .values(status=status, result_json=json.dumps(result),
                error=error, updated_at=datetime.now(UTC))
        .execution_options(synchronize_session=False))
    await db.commit()
    _clear_media_job_cancel(job.id)
    if not settled.rowcount:
        return False
    job.status, job.result_json, job.error = status, json.dumps(result), error
    job.updated_at = datetime.now(UTC)
    return True


async def _finish_cancelled(db: AsyncSession, job: MediaJob, record, result: dict) -> None:
    """Write the cancelled terminal state (SG-0429, D-R4): stop after
    the current unit of work, keep completed work in ``result``, mirror
    ``CANCELLED`` onto the RunStore."""
    won = await _settle_media_job(db, job, "cancelled", result, None)
    if won and record:
        try:
            record.transition(RunState.CANCELLED)
        except Exception:  # noqa: BLE001 — mirror is best-effort
            pass


class MediaJobIn(BaseModel):
    kind: str
    text: str | None = Field(default=None, max_length=8000)
    voice: str | None = None
    media_id: str | None = None
    prompt: str | None = Field(default=None, max_length=2000)
    style: str | None = None
    size: str | None = None
    n: int = Field(default=1, ge=1, le=4)
    # Batch 11 staged pipeline (the media stage pipeline pattern, non-video):
    # {"stages": [{name, action, checkpoint_required, max_revisions,
    #              budget_cap_usd, produces, input: {...}}]}.
    pipeline: dict | None = None
    budget_cap_usd: float | None = None
    chapters: list[dict] | None = None
    # P3-41 motion explainer studio: Manim-style scene + storyboard steps.
    # The scene rides input_json (no new table/column, no Alembic).
    scene_code: str | None = Field(default=None, max_length=20000)
    steps: list[dict] | None = None
    quality: str | None = None
    engine: str | None = None
    title: str | None = Field(default=None, max_length=200)
    # P8-MEDIA-1 video/music generation. api_key is per-job only:
    # stripped before input_json is persisted (see create_media_job).
    api_key: str | None = Field(default=None, max_length=512)
    provider_base_url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=200)
    lyrics: str | None = Field(default=None, max_length=8000)
    # P16-CAPABILITY local edit: operation id + input media ids +
    # bounded options (whitelisted in backend/local_media_edit.py).
    operation: str | None = Field(default=None, max_length=60)
    media_ids: list[str] | None = Field(default=None, max_length=20)
    edit_options: dict | None = None
    duration_seconds: int | None = Field(default=None, ge=1, le=600)
    # P16-REF2 fetch_url / storyboard_video inputs (bounded in
    # backend/media_fetch.py and backend/storyboard_video.py).
    url: str | None = Field(default=None, max_length=2000)
    fetch_mode: str | None = Field(default=None, max_length=20)
    max_height: int | None = None
    scenes: list[dict] | None = Field(default=None, max_length=30)


def _transcribe_job_audio(media_id: str, user_id: str) -> dict:
    from .media_routes import _stored_media_file, load_media_attachment
    from ..voice import transcribe

    # Legacy-allowance (Phase 5): the audio belongs to this caller's
    # own media job, so an ownerless sidecar stays transcribable
    # here; a sidecar owned by another account still loads to
    # nothing for this caller (see load_media_attachment).
    attachment = load_media_attachment(media_id, user_id=user_id, require_owner=False)
    if attachment is None or attachment.kind != "audio":
        raise RuntimeError("Audio media not found")
    path = _stored_media_file(attachment)
    if path is None:
        raise RuntimeError("Audio file not found on disk")
    return {"text": transcribe(path.read_bytes(), attachment.filename)}


def _run_pipeline_stage(stage: dict, inp: dict, user_id: str) -> dict:
    """Execute one pipeline stage through existing engines / pure
    helpers. Unknown actions were rejected at creation (422); an
    engine failure here fails the job with the engine's message."""
    from ..media_pipeline.audio import (
        audiobook_plan, render_ass_word_level, render_srt, render_vtt,
        validate_segments,
    )
    from ..media_pipeline.design import critique_prototype
    from ..media_pipeline.overlay import render_overlay_svg
    from ..media_pipeline.storyboard import still_prompts

    action = stage.get("action")
    sinput = dict(stage.get("input") or {})
    if action == "image":
        from ..image_gen import generate_images
        from ..image_gen.service import describe_image_recipient
        # SG-0139 (D-SN-14): resolve the recipient BEFORE the work, so
        # a failed stage still records the engine its prompt went to.
        recipient = describe_image_recipient()
        atts = generate_images(sinput.get("prompt", inp.get("prompt", "")),
                               style=sinput.get("style", inp.get("style")),
                               size=sinput.get("size", inp.get("size")),
                               n=int(sinput.get("n", inp.get("n", 1))), owner_id=user_id)
        out = {"images": [a.model_dump(mode="json") for a in atts]}
        if recipient is not None:
            out["recipient"] = recipient
        return out
    if action in ("tts", "voice_script"):
        from ..api_routes.media_routes import save_media_file
        from ..voice import describe_recipient, synthesize
        recipient = describe_recipient("tts")
        audio, mime = synthesize(sinput.get("text", inp.get("text", "")),
                                 sinput.get("voice", inp.get("voice")))
        att = save_media_file(audio, f"pipeline-{stage.get('name', 'audio')}.wav", mime, owner_id=user_id)
        out = {"media_id": att.id, "url": att.url, "mime_type": att.mime_type}
        if recipient is not None:
            out["recipient"] = recipient
        return out
    if action == "transcribe":
        from ..voice import describe_recipient
        recipient = describe_recipient("stt")
        out = _transcribe_job_audio(sinput.get("media_id", inp.get("media_id", "")), user_id)
        if recipient is not None:
            out["recipient"] = recipient
        return out
    if action == "diagram_validate":
        from ..diagram_ir import validate_diagram
        doc = sinput.get("diagram") or inp.get("diagram")
        if not isinstance(doc, dict):
            raise RuntimeError("diagram_validate stage needs input.diagram")
        return {"diagnostics": validate_diagram(doc),
                "valid": validate_diagram(doc) == []}
    if action == "design_critique":
        html = sinput.get("html", inp.get("html", ""))
        return {"findings": critique_prototype(html)}
    if action == "subtitle":
        segments = sinput.get("segments") or inp.get("segments")
        errs = validate_segments(segments)
        if errs:
            raise RuntimeError(f"invalid subtitle segments: {errs[0]['message']}")
        return {"srt": render_srt(segments), "vtt": render_vtt(segments),
                "ass": render_ass_word_level(segments)}
    if action == "overlay":
        return {"svg": render_overlay_svg(sinput.get("annotations") or [])}
    if action == "storyboard":
        plan = sinput.get("plan") or inp.get("plan")
        return {"stills": still_prompts(plan)}
    if action == "audiobook_plan":
        return audiobook_plan(sinput.get("text", inp.get("text", "")),
                              seed=int(sinput.get("seed", 0)),
                              chapters=sinput.get("chapters") or inp.get("chapters"))
    raise RuntimeError(f"Unknown pipeline stage action: {action}")


def _recipient_for_kind(kind: str) -> dict | None:
    """Per-call recipient record for a non-pipeline media job (SG-0139, D-SN-14).

    Resolves through the SAME engine selection the executor uses
    (``voice.describe_recipient`` / ``image_gen.describe_image_recipient``),
    so the recorded recipient is the engine the job's data is actually
    passed to — never invented. None when no engine resolves (the job
    then fails with the engine's unavailable error, and no recipient
    is recorded).
    """
    if kind == "transcribe":
        from ..voice import describe_recipient

        return describe_recipient("stt")
    if kind in ("tts", "dub", "audiobook"):
        from ..voice import describe_recipient

        return describe_recipient("tts")
    if kind == "image":
        from ..image_gen.service import describe_image_recipient

        return describe_image_recipient()
    if kind in ("video", "music"):
        return None  # resolved inside _run_generation_job (needs input)
    if kind == "video_summary":
        # The transcript half goes to the staged STT engine; the frame
        # inventory is local ffmpeg work and has no engine recipient.
        from ..voice import describe_recipient

        return describe_recipient("stt")
    return None


def _load_video_media(media_id: str, user_id: str):
    """Load a video media attachment's stored file (D-VIS-6).

    Mirrors ``_transcribe_job_audio``: legacy-allowance (Phase 5) —
    the video belongs to this caller's own media job, so an ownerless
    sidecar stays usable here; a sidecar owned by another account
    still loads to nothing for this caller.
    """
    from .media_routes import _stored_media_file, load_media_attachment

    attachment = load_media_attachment(media_id, user_id=user_id, require_owner=False)
    if attachment is None or attachment.kind != "video":
        raise RuntimeError("Video media not found")
    path = _stored_media_file(attachment)
    if path is None:
        raise RuntimeError("Video file not found on disk")
    return path


def _video_frame_inventory(video_path, user_id: str,
                           interval_s: float = 5.0) -> tuple[dict, list[dict]]:
    """Probe a video and build its timestamped frame inventory.

    Returns ``(probe, frames)`` where each frame is ``{timestamp_s,
    media_id, url, width, height, analysis}`` — the frame PNG is saved
    as an image media attachment owned by the job owner, so it stays
    retrievable through the normal media routes. A missing
    ffmpeg/ffprobe binary raises VideoToolError (a job failure with
    the plain message), never fabricated frames.
    """
    import tempfile
    from pathlib import Path

    from ..vision.video import extract_frames, probe_video
    from .media_routes import save_media_file_from_path

    probe = probe_video(video_path)
    frames: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="sangam-video-frames-") as tmp:
        extracted = extract_frames(video_path, interval_s=interval_s,
                                   out_dir=tmp)
        for frame in extracted:
            png = Path(frame["file"])
            att = save_media_file_from_path(
                png, f"video-frame-{frame['timestamp_s']:.3f}.png",
                "image/png", owner_id=user_id)
            analysis = frame["analysis"]
            frames.append({
                "timestamp_s": frame["timestamp_s"],
                "media_id": att.id,
                "url": att.url,
                "width": analysis["width"],
                "height": analysis["height"],
                "analysis": analysis,
            })
    return probe, frames


def _job_out(job: MediaJob) -> dict:
    # D-STAB6-3: corrupt input/result degrade to {} — the job stays
    # listed/pollable; approve/execute handle the empty value honestly.
    return {
        "id": job.id, "kind": job.kind, "status": job.status,
        "input": loads_or(job.input_json, {}),
        "result": loads_or(job.result_json, {}),
        "error": job.error,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
    }



async def _run_generation_job(db, job, inp, user_id, *, api_key, result):
    """P8-MEDIA-1: video/music generation via the provider adapters.

    Create -> poll (mirroring provider status/progress into the job
    result so the UI poll shows real progress) -> download -> save as
    owner-scoped media. The per-job key arrives via the background
    closure only; it is never read from (or written to) input_json.
    Provider failure/timeout fails the job with the provider's
    message; cancel between polls keeps the provider job id.
    """
    import asyncio

    from starlette.concurrency import run_in_threadpool

    from .. import media_gen
    from .media_routes import _stored_media_file, load_media_attachment, save_media_file

    kind = job.kind
    try:
        cfg = media_gen.resolve_config(
            kind, base_url=inp.get("provider_base_url"), api_key=api_key,
            model=inp.get("model"))
    except media_gen.MediaGenUnavailable as exc:
        raise RuntimeError(str(exc)) from exc
    result = {**result, "recipient": cfg.recipient()}

    reference = None
    if kind == "video" and inp.get("media_id"):
        # FIX11-PERF: sidecar read + whole reference image off-loop.
        def _load_reference():
            att = load_media_attachment(inp["media_id"], user_id=user_id,
                                        require_owner=False)
            path = _stored_media_file(att) \
                if att and att.kind == "image" else None
            if path is None:
                raise RuntimeError("Reference image not found")
            return path.read_bytes()

        reference = await asyncio.to_thread(_load_reference)

    def _create():
        if kind == "video":
            return media_gen.create_video_job(
                cfg, prompt=inp.get("prompt", ""),
                seconds=inp.get("duration_seconds"), size=inp.get("size"),
                reference_image=reference)
        return media_gen.create_music_job(
            cfg, prompt=inp.get("prompt", ""), lyrics=inp.get("lyrics"),
            duration_seconds=inp.get("duration_seconds"))

    created = await run_in_threadpool(_create)
    if isinstance(created, tuple):  # music provider answered synchronously
        data, mime = created
        if media_gen._sniff_audio(data) is None:
            raise RuntimeError(
                "The music provider returned bytes that are not "
                "recognisable audio; nothing was saved.")
        att = await asyncio.to_thread(
            save_media_file, data, "generated-music.mp3"
            if "mpeg" in mime else "generated-music.wav",
            mime, owner_id=user_id)
        return {**result, "media_id": att.id, "url": att.url,
                "mime_type": att.mime_type, "provider_status": "completed"}

    provider_job = created
    import time as _time

    deadline = _time.monotonic() + media_gen.POLL_TIMEOUT_SECONDS
    while True:
        result = {**result, "provider_job_id": provider_job.provider_id,
                  "provider_status": provider_job.status,
                  "provider_progress": provider_job.progress}
        if provider_job.status in media_gen.DONE_STATUSES:
            data, mime = await run_in_threadpool(
                media_gen.fetch_content, cfg, provider_job)
            ext = {"video/mp4": "mp4", "audio/mpeg": "mp3",
                   "audio/wav": "wav", "audio/ogg": "ogg",
                   "audio/mp4": "m4a"}.get(mime, "bin")
            att = await asyncio.to_thread(
                save_media_file, data, f"generated-{kind}.{ext}", mime,
                owner_id=user_id)
            return {**result, "media_id": att.id, "url": att.url,
                    "mime_type": att.mime_type}
        if provider_job.status in media_gen.FAILED_STATUSES:
            # Keep provider id/status in the failed result (merged by
            # the caller's failure path via ``result`` mutation below).
            job.result_json = json.dumps(result)
            raise RuntimeError(
                provider_job.error
                or f"The {kind} provider reported the job failed.")
        if is_media_job_cancelled(job.id):
            job.result_json = json.dumps(result)
            raise RuntimeError("cancelled")
        if _time.monotonic() >= deadline:
            job.result_json = json.dumps(result)
            raise RuntimeError(
                f"The {kind} provider job did not finish within "
                f"{int(media_gen.POLL_TIMEOUT_SECONDS // 60)} minutes "
                f"(provider job {provider_job.provider_id}, last status "
                f"{provider_job.status}). It may still finish at the provider.")
        # Mirror progress for UI polling, then wait one interval in
        # small slices so cancel stays responsive. P41-STRESS: the
        # mirror is conditional on still-running, so it can never
        # rewrite a job another writer already settled.
        job.result_json = json.dumps(result)
        await db.execute(
            update(MediaJob)
            .where(MediaJob.id == job.id, MediaJob.status == "running")
            .values(result_json=job.result_json,
                    updated_at=datetime.now(UTC))
            .execution_options(synchronize_session=False))
        await db.commit()
        waited = 0.0
        while waited < media_gen.POLL_INTERVAL_SECONDS:
            if is_media_job_cancelled(job.id):
                break
            await asyncio.sleep(min(0.5, media_gen.POLL_INTERVAL_SECONDS))
            waited += 0.5
        if is_media_job_cancelled(job.id):
            continue
        provider_job = await run_in_threadpool(
            media_gen.poll_job, cfg, provider_job.provider_id)


async def _execute_media_job(job_id: str, user_id: str,
                             api_key: str | None = None) -> None:
    """Background worker: run one media job to completion, then mirror
    the outcome onto the RunStore (Runs centre visibility).

    Pipeline jobs run stages in order; a checkpoint_required stage
    pauses the job in ``awaiting_approval`` (state lives in
    result_json.pipeline_state) and approve resumes from the next
    stage. Pipeline cost is recorded only from engine reports (none
    of Sangam's engines report one today, so cost is honestly
    ``known: false`` and never trips a budget cap on invented data).
    """
    from ..feature_flags import is_enabled

    async with AsyncSessionLocal() as db:
        job = await db.get(MediaJob, job_id)
        if not job or job.user_id != user_id:
            return
        # P36-STRESS: claim conditionally. The old refresh-then-write
        # still had a window: cancel could mark a pending job
        # cancelled between the refresh and the commit, and this
        # write clobbered it back to running (SG-0429's race, one
        # step later). The conditional update only claims a job
        # still pending (fresh create/retry/motion tool) or running
        # (approve already transitioned it); cancelled, terminal and
        # checkpoint-paused jobs are never claimed here.
        # D-STAB6-3/P36-STRESS: corrupt input/result degrade to {}
        # for the pre-claim read — including non-dict JSON and a
        # non-integer next_stage, which used to crash before the
        # try below and strand the job in pending; the work below
        # fails the job with a named error instead.
        inp0 = loads_or(job.input_json, {})
        if not isinstance(inp0, dict):
            inp0 = {}
        prev = loads_or(job.result_json, {})
        if not isinstance(prev, dict):
            prev = {}
        state = prev.get("pipeline_state") or {}
        if not isinstance(state, dict):
            state = {}
        start_at = 0
        if inp0.get("pipeline"):
            raw_start = state.get("next_stage", 0)
            if isinstance(raw_start, int) \
                    and not isinstance(raw_start, bool) \
                    and raw_start > 0:
                start_at = raw_start
        claimed = await db.execute(
            update(MediaJob)
            .where(MediaJob.id == job_id,
                   MediaJob.user_id == user_id,
                   MediaJob.status.in_(("pending", "running")))
            .values(status="running",
                    updated_at=datetime.now(UTC)))
        if not claimed.rowcount:
            await db.rollback()
            return
        await db.commit()
        await db.refresh(job)
        record = None
        try:
            record = run_store.create(kind=f"media-{job.kind}", owner_id=user_id,
                                      title=f"Media job: {job.kind}", run_id=job.id)
            record.transition(RunState.RUNNING)
        except Exception as exc:
            # P4-B2 (P2-11): the media job itself carries status, so
            # the swallow stays — but a failed run-store record must
            # be observable (same class as P1-3, quieter).
            logger.warning("Media job run-store record failed: %s", exc)
            record = None
        inp = inp0
        # SG-0139 (D-SN-14): resolve the recipient BEFORE the work, so
        # a failed or cancelled job still records the engine its data
        # went to. Pipeline jobs aggregate per-stage recipients instead
        # (``recipients``); a single-kind job records ``recipient``.
        # ``result`` starts as the previous result (a resumed job keeps
        # it) with the recipient merged in, so every terminal path
        # below — success, cancel, pause, failure — carries it.
        kind_recipient = None if inp.get("pipeline") else _recipient_for_kind(job.kind)
        stage_recipients: list[dict] = list(
            (prev.get("recipients") or [])
            if isinstance(prev.get("recipients"), list) else [])
        result: dict = dict(prev)
        if kind_recipient is not None:
            result["recipient"] = kind_recipient
        # Cancel arriving before the worker's first unit of work.
        if is_media_job_cancelled(job_id):
            await _finish_cancelled(db, job, record, dict(result))
            return
        try:
            if inp.get("pipeline"):
                from ..media_pipeline.stages import CostRecord
                stages = inp["pipeline"].get("stages")                     if isinstance(inp["pipeline"], dict) else None
                if not isinstance(stages, list) or not all(
                        isinstance(s, dict) for s in stages):
                    raise RuntimeError(
                        "Stored pipeline is damaged (stages is not a "
                        "list of stage objects); create the job again.")
                stage_results = dict(result.get("stage_results") or {}) \
                    if isinstance(result.get("stage_results"), dict) else {}
                # P41-STRESS corrupt sweep: a stage_states list that
                # does not line up with the stages (torn/foreign
                # result_json) used to IndexError mid-run; rebuild it.
                saved_states = state.get("stages")
                if isinstance(saved_states, list) \
                        and len(saved_states) == len(stages) \
                        and all(isinstance(s, dict) for s in saved_states):
                    stage_states = list(saved_states)
                else:
                    stage_states = [{"name": s.get("name"),
                                     "status": "pending"} for s in stages]
                cost = CostRecord()
                paused = False

                def _pipeline_partial(next_stage: int) -> dict:
                    # SG-0139 (D-SN-14): a paused/cancelled pipeline
                    # carries the stage recipients collected so far.
                    out = {**result, "stage_results": stage_results,
                           "pipeline_state": {
                               "next_stage": next_stage, "stages": stage_states,
                               "revisions": state.get("revisions", {}),
                               "cost": cost.as_dict()}}
                    if stage_recipients:
                        out["recipients"] = list(stage_recipients)
                    return out

                for idx in range(start_at, len(stages)):
                    if is_media_job_cancelled(job_id):
                        await _finish_cancelled(db, job, record, _pipeline_partial(idx))
                        return
                    stage = stages[idx]
                    stage_states[idx]["status"] = "running"
                    # FIX11-PERF: stages are sync engine work
                    # (image/TTS/transcribe) — never on the loop.
                    stage_out = await asyncio.to_thread(
                        _run_pipeline_stage, stage, inp, user_id)
                    stage_results[stage.get("name")] = stage_out
                    # SG-0139 (D-SN-14): aggregate the stage recipient
                    # (engine-backed stages only), deduped.
                    stage_recipient = stage_out.get("recipient") if isinstance(stage_out, dict) else None
                    if isinstance(stage_recipient, dict) and stage_recipient not in stage_recipients:
                        stage_recipients.append(stage_recipient)
                    stage_states[idx]["status"] = "done"
                    if stage.get("checkpoint_required"):
                        if is_media_job_cancelled(job_id):
                            await _finish_cancelled(
                                db, job, record, _pipeline_partial(idx + 1))
                            return
                        await _settle_media_job(db, job, "awaiting_approval", {
                            **result, "stage_results": stage_results,
                            **({"recipients": list(stage_recipients)} if stage_recipients else {}),
                            "pipeline_state": {
                                "next_stage": idx + 1, "stages": stage_states,
                                "revisions": state.get("revisions", {}),
                                "cost": cost.as_dict(),
                                "paused_at_stage": stage.get("name")}}, None)
                        return
                result = {**result, "stage_results": stage_results,
                          "pipeline_state": {"next_stage": len(stages),
                                             "stages": stage_states,
                                             "revisions": state.get("revisions", {}),
                                             "cost": cost.as_dict()}}
            elif job.kind == "audiobook":
                if not is_enabled("voice"):
                    raise RuntimeError("Voice is not enabled")
                from ..api_routes.media_routes import save_media_file
                from ..media_pipeline.audio import audiobook_plan
                from ..voice import synthesize_chunked
                plan = audiobook_plan(inp.get("text", ""),
                                      chapters=inp.get("chapters"))
                rendered = []
                for chapter in plan["chapters"]:
                    for span in chapter["spans"]:
                        if is_media_job_cancelled(job_id):
                            await _finish_cancelled(
                                db, job, record, {**result, "plan": plan, "rendered": rendered})
                            return
                        def _render_span(span=span):
                            out = synthesize_chunked(
                                span["text"], inp.get("voice"))
                            return save_media_file(
                                out["audio"], "audiobook-span.wav",
                                out["mime"], owner_id=user_id)

                        att = await asyncio.to_thread(_render_span)
                        rendered.append({"chapter": chapter["title"],
                                         "media_id": att.id, "url": att.url})
                result = {"plan": plan, "rendered": rendered}
            elif job.kind == "transcribe":
                if not is_enabled("voice"):
                    raise RuntimeError("Voice is not enabled")
                result = await asyncio.to_thread(
                    _transcribe_job_audio, inp.get("media_id", ""), user_id)
            elif job.kind in ("tts", "dub"):
                if not is_enabled("voice"):
                    raise RuntimeError("Voice is not enabled")
                from ..api_routes.media_routes import save_media_file
                from ..voice import synthesize

                def _synth_and_save():
                    audio, mime = synthesize(
                        inp.get("text", ""), inp.get("voice"))
                    return save_media_file(
                        audio, f"media-job-{job.id}.wav", mime,
                        owner_id=user_id)

                att = await asyncio.to_thread(_synth_and_save)
                result = {"media_id": att.id, "url": att.url, "mime_type": att.mime_type}
            elif job.kind == "image":
                if not is_enabled("image_gen"):
                    raise RuntimeError("Image generation is not enabled")
                from ..image_gen import generate_images

                attachments = await asyncio.to_thread(
                    generate_images,
                    inp.get("prompt", ""), style=inp.get("style"),
                    size=inp.get("size"), n=int(inp.get("n", 1)),
                    owner_id=user_id, source_run_id=job.id)
                result = {"images": [a.model_dump(mode="json") for a in attachments]}
            elif job.kind == "video_frames":
                # D-VIS-6: probe + timestamped frame inventory. No engine
                # is involved (local ffmpeg work); semantic frame content
                # stays provider-dependent and is not claimed here.
                def _frames():
                    video_path = _load_video_media(
                        inp.get("media_id", ""), user_id)
                    return _video_frame_inventory(video_path, user_id)

                probe, frames = await asyncio.to_thread(_frames)
                result = {"probe": probe, "frames": frames,
                          "frame_count": len(frames)}
            elif job.kind == "video_summary":
                # FIX11-PERF: ffmpeg probe/frames, audio extraction,
                # transcription and summarise are all synchronous —
                # run the whole branch in a worker thread.
                _summary_partial: dict = {}

                def _video_summary():
                    # D-VIS-7: timestamp-aware summary. The frame inventory is
                    # merged into the result BEFORE transcription, so a
                    # no-engine failure still preserves the frames in the
                    # failed result (the existing failed-result pattern).
                    from ..document_capability import summarize
                    from ..vision.video import extract_audio_wav
                    from ..voice import transcribe

                    video_path = _load_video_media(inp.get("media_id", ""), user_id)
                    probe, frames = _video_frame_inventory(video_path, user_id)
                    result = {"probe": probe, "frames": frames,
                              "frame_count": len(frames),
                              "transcript": None, "summary": None}
                    # A later failure still preserves the frames in
                    # the failed result (the pre-existing pattern).
                    _summary_partial.update(result)
                    if probe.get("has_audio"):
                        import tempfile

                        with tempfile.TemporaryDirectory(prefix="sangam-video-audio-") as tmp:
                            wav_path = extract_audio_wav(video_path, f"{tmp}/audio.wav")
                            transcript = transcribe(wav_path.read_bytes(), "video-audio.wav")
                        summary = summarize(transcript, style="medium", format="paragraph")
                        result["transcript"] = transcript
                        result["summary"] = summary["summary"]
                        result["summary_sentences"] = summary["sentences"]
                    else:
                        result["audio_note"] = ("This video has no audio track, "
                                                "so there is no transcript to summarize.")
                    return result

                try:
                    result = await asyncio.to_thread(_video_summary)
                except Exception:
                    if _summary_partial:
                        result = {**result, **_summary_partial}
                    raise
            elif job.kind == "fetch_url":
                # P16-REF2: external downloader on this computer;
                # no engine recipient (the link host is the source,
                # recorded plainly in the result).
                result = await asyncio.to_thread(_run_fetch_url, inp, user_id)
            elif job.kind == "storyboard_video":
                result = await asyncio.to_thread(
                    _run_storyboard, inp, user_id)
            elif job.kind == "local_edit":
                # P16-CAPABILITY: ffmpeg on this computer; no engine
                # recipient exists and none is recorded.
                result = await asyncio.to_thread(
                    _run_local_edit, inp, user_id)
            elif job.kind == "motion":
                # P3-41 motion explainer studio: Manim-style scene ->
                # MP4 + per-step storyboard frames (the manimgx inspect
                # loop). The scene was AST-gated at create time; the
                # render runs in a separate interpreter (never imported
                # into the server). An unavailable engine fails the job
                # with its message — never a fabricated video.
                from backend.motion_explainer import (  # noqa: PLC0415 — lazy: branch-local import, same pattern as the other job kinds
                    persist_motion_result,
                    render_motion_scene,
                )

                rendered = await render_motion_scene(
                    inp.get("scene_code", ""), inp.get("steps"),
                    quality=inp.get("quality") or "medium",
                    engine=inp.get("engine") or "auto")
                result = await asyncio.to_thread(
                    persist_motion_result, rendered, user_id,
                    job_id=job.id, title=inp.get("title"))
            elif job.kind in ("video", "music"):
                result = await _run_generation_job(
                    db, job, inp, user_id, api_key=api_key, result=result)
            else:
                raise RuntimeError(f"Unknown media job kind: {job.kind}")
            # SG-0139 (D-SN-14): the single-kind branches above reassign
            # ``result`` — merge the recipient back in here, so the
            # success / cancel-after-work paths below always carry it.
            # (Pipeline jobs merged their stage recipients into
            # ``stage_recipients`` during the loop; they land here.)
            if kind_recipient is not None:
                result["recipient"] = kind_recipient
            if stage_recipients:
                result["recipients"] = list(stage_recipients)
            # Cancel arriving during the (single-shot) unit of work: the
            # work is done but the job is marked cancelled with the
            # result kept (D-R4), never silently flipped to succeeded.
            if is_media_job_cancelled(job_id):
                await _finish_cancelled(db, job, record, result)
                return
            won = await _settle_media_job(db, job, "succeeded", result, None)
            if won and record:
                try:
                    record.transition(
                        RunState.CANCELLED if job.status == "cancelled"
                        else RunState.SUCCEEDED)
                except Exception:
                    pass
            return
        except Exception as exc:  # noqa: BLE001 — job failure is data, not a crash
            if is_media_job_cancelled(job_id):
                # A cancel that landed as the work failed: cancelled
                # wins over failed, keeping whatever stages completed.
                mirrored = loads_or(job.result_json, {})
                partial = {**(mirrored if isinstance(mirrored, dict) else {}),
                           **result}
                stage_results = locals().get("stage_results")
                if isinstance(stage_results, dict):
                    partial["stage_results"] = stage_results
                if stage_recipients:
                    partial["recipients"] = list(stage_recipients)
                await _finish_cancelled(db, job, record, partial)
                return
            failure_error = plain_failure_message(exc, "That media job could not finish. Your files were kept — "
                "try again, or choose a different file or model.")
            # SG-0139 (D-SN-14): a failed job still records its
            # recipient — ``result`` still carries the pre-work merge
            # (the branches reassign only on success), plus any stage
            # recipients collected before the failure.
            # P8-MEDIA-1: a branch may have mirrored partial progress
            # into job.result_json before failing (provider job id /
            # status for video/music) — keep it under the merge.
            mirrored = loads_or(job.result_json, {})
            failed_result = {**(mirrored if isinstance(mirrored, dict) else {}),
                             **result}
            if isinstance(mirrored, dict):
                for key in ("provider_job_id", "provider_status",
                            "provider_progress", "recipient"):
                    if key in mirrored and key not in result:
                        failed_result[key] = mirrored[key]
            if stage_recipients:
                failed_result["recipients"] = list(stage_recipients)
            won = await _settle_media_job(
                db, job, "failed", failed_result, failure_error)
            if won and record:
                try:
                    record.transition(
                        RunState.CANCELLED if job.status == "cancelled"
                        else RunState.FAILED,
                        error=None if job.status == "cancelled"
                        else failure_error)
                except Exception:
                    pass


def _load_edit_inputs(media_ids: list[str], operation: str, user_id: str):
    """Resolve local-edit inputs to stored paths, owner-scoped with
    the same legacy allowance as the video kinds. Wrong kind or a
    file this account cannot see is a plain error, never a guess."""
    from ..local_media_edit import OPERATIONS
    from .media_routes import _stored_media_file, load_media_attachment

    want = OPERATIONS[operation]["kind"]
    paths = []
    for media_id in media_ids:
        attachment = load_media_attachment(
            media_id, user_id=user_id, require_owner=False)
        if attachment is None:
            raise RuntimeError("That code does not match a file in your gallery. Copy the code shown under the result, then try again. Nothing was started.")
        if attachment.kind != want:
            raise RuntimeError(
                f"{OPERATIONS[operation]['label']} needs a {want} "
                f"file; that code is for a {attachment.kind} file. "
                "Nothing was started.")
        path = _stored_media_file(attachment)
        if path is None:
            raise RuntimeError("That gallery file is missing from this computer, so it cannot be edited. Nothing was started.")
        paths.append(path)
    return paths


# FIX40-D: local-edit/fetch/storyboard persist streamed — each
# read the whole rendered/downloaded video into RAM beside the
# stored copy (the FIX39-D motion precedent, same helper).
def _run_local_edit(inp: dict, user_id: str) -> dict:
    import tempfile
    from pathlib import Path

    from ..local_media_edit import OPERATIONS, run_operation
    from .media_routes import save_media_file_from_path

    operation = inp.get("operation") or ""
    media_ids = inp.get("media_ids") or ([inp["media_id"]] if inp.get("media_id") else [])
    paths = _load_edit_inputs(list(media_ids), operation, user_id)
    with tempfile.TemporaryDirectory(prefix="sangam-local-edit-") as tmp:
        done = run_operation(operation, paths, Path(tmp), inp.get("edit_options"))
        att = save_media_file_from_path(done["path"],
                              done["filename"], done["mime_type"],
                              owner_id=user_id)
    return {"media_id": att.id, "url": att.url, "mime_type": att.mime_type,
            "operation": operation,
            "operation_label": OPERATIONS[operation]["label"],
            "output": done["output"], "note": done["note"],
            "ran_on": "this computer"}



def _run_fetch_url(inp: dict, user_id: str) -> dict:
    import tempfile
    from pathlib import Path
    from urllib.parse import urlparse

    from ..media_fetch import fetch_url
    from .media_routes import save_media_file_from_path

    with tempfile.TemporaryDirectory(prefix="sangam-fetch-") as tmp:
        done = fetch_url(inp.get("url") or "", Path(tmp),
                         mode=inp.get("fetch_mode") or "video",
                         max_height=inp.get("max_height") or 720)
        att = save_media_file_from_path(done["path"],
                              done["filename"], done["mime_type"],
                              owner_id=user_id)
    return {"media_id": att.id, "url": att.url, "mime_type": att.mime_type,
            "mode": done["mode"], "bytes": done["bytes"],
            "source_host": urlparse(inp.get("url") or "").hostname,
            "ran_on": "this computer",
            "note": "Saved on this computer. Only keep media you "
                    "have the right to save."}


def _run_storyboard(inp: dict, user_id: str) -> dict:
    import tempfile
    from pathlib import Path

    from ..storyboard_video import render_storyboard
    from .media_routes import save_media_file_from_path

    with tempfile.TemporaryDirectory(prefix="sangam-storyboard-") as tmp:
        done = render_storyboard(inp.get("scenes") or [], Path(tmp),
                                 title=inp.get("title") or "")
        att = save_media_file_from_path(done["path"],
                              done["filename"], done["mime_type"],
                              owner_id=user_id)
    return {"media_id": att.id, "url": att.url, "mime_type": att.mime_type,
            "scene_count": done["scene_count"], "seconds": done["seconds"],
            "ran_on": "this computer"}


# P36-STRESS: bounded job inputs. The text/prompt/scene fields were
# capped in the schema, but chapters/steps/pipeline/edit_options/
# scenes and the short string fields were not: an 8 MiB body (the
# ordinary body cap) could persist as input_json and, for audiobook
# chapters, fan out into ~10,000 TTS spans — the text field's
# 8,000-char cap bypassed through chapters. Bounds are generous
# (a 200-chapter, 200k-char audiobook is far past the UI, which
# sends text only) and enforced here, handler-level, so the
# OpenAPI schema is unchanged. A bad shape is a named 422 up
# front, not a job that crashes in the worker.
_MAX_CHAPTERS = 200
_MAX_CHAPTER_TEXT_CHARS = 200_000
_MAX_STEPS = 200
_MAX_STRUCTURED_JSON_CHARS = 200_000
_STRING_CAPS = {
    "kind": 32, "media_id": 64, "voice": 200, "style": 500,
    "size": 32, "quality": 64, "engine": 64,
}


def _validate_job_bounds(payload: MediaJobIn) -> None:
    for field, cap in _STRING_CAPS.items():
        value = getattr(payload, field)
        if value is not None and len(value) > cap:
            raise HTTPException(
                status_code=422,
                detail=f"That entry is too long (over {cap} characters). Shorten it, then try again. Nothing was started.")
    if payload.budget_cap_usd is not None:
        if not math.isfinite(payload.budget_cap_usd) \
                or payload.budget_cap_usd < 0:
            raise HTTPException(
                status_code=422,
                detail="The spending limit must be a number of dollars, zero or more. Check it, then try again. Nothing was started.")
    if payload.chapters is not None:
        if len(payload.chapters) > _MAX_CHAPTERS:
            raise HTTPException(
                status_code=422,
                detail=f"That book has too many chapters (over {_MAX_CHAPTERS}). Split it into smaller books, then try again. Nothing was started.")
        total = 0
        for chapter in payload.chapters:
            text = chapter.get("text", "")
            title = chapter.get("title", "")
            if not isinstance(text, str) \
                    or not isinstance(title, str):
                raise HTTPException(
                    status_code=422,
                    detail="Each chapter needs its words and its title written as text. Check the chapters, then try again. Nothing was started.")
            total += len(text)
        if total > _MAX_CHAPTER_TEXT_CHARS:
            raise HTTPException(
                status_code=422,
                detail=f"The chapters together are too long (over "
                       f"{_MAX_CHAPTER_TEXT_CHARS:,} characters). Split the book, then try again. Nothing was started.")
    if payload.steps is not None and len(payload.steps) > _MAX_STEPS:
        raise HTTPException(
            status_code=422,
            detail=f"That job has too many steps (over {_MAX_STEPS}). Split it into smaller jobs, then try again. Nothing was started.")
    if payload.pipeline is not None:
        # P41-STRESS: the 200k-char cap still allowed ~2,000 tiny
        # stages, each an engine call; bound the fan-out itself.
        stages = payload.pipeline.get("stages")
        if stages is not None:
            if not isinstance(stages, list) or len(stages) > 50 or not all(
                    isinstance(s, dict) for s in stages):
                raise HTTPException(
                    status_code=422,
                    detail="That series of steps is too long or could not be read (at most 50 steps). Check it, then try again. Nothing was started.")
            for stage in stages:
                for key in ("name", "action"):
                    value = stage.get(key)
                    if value is not None and (
                            not isinstance(value, str) or len(value) > 100):
                        raise HTTPException(
                            status_code=422,
                            detail="Each step needs a short name written as text "
                                   "(at most 100 characters). Check the steps, then try again. Nothing was started.")
    for field in ("pipeline", "edit_options", "scenes"):
        value = getattr(payload, field)
        if value is not None \
                and len(json.dumps(value)) > _MAX_STRUCTURED_JSON_CHARS:
            raise HTTPException(
                status_code=422,
                detail=f"That entry is too large "
                       f"(over {_MAX_STRUCTURED_JSON_CHARS:,} characters). Make it smaller, then try again. Nothing was started.")


def _validate_motion_payload(payload: MediaJobIn) -> None:
    """P3-41: validate a motion job up front (422, not a job that fails
    later) — the AST gate runs here too so a blocked import never even
    becomes a job."""
    from backend.motion_explainer import (  # noqa: PLC0415 — lazy: the
        # motion stack is heavy and only a motion job needs it
        ENGINE_CHOICES,
        QUALITIES,
        SceneValidationError,
        validate_scene_code,
        validate_steps,
    )

    if not (payload.scene_code or "").strip():
        raise HTTPException(status_code=422, detail="Write the scene first, then try again. Nothing was started.")
    if payload.quality is not None and payload.quality not in QUALITIES:
        raise HTTPException(
            status_code=422,
            detail="That picture quality choice is not known here. Choose one of the qualities offered, then try again. Nothing was started.")
    if payload.engine is not None and payload.engine not in ENGINE_CHOICES:
        raise HTTPException(
            status_code=422,
            detail="That rendering choice is not known here. Choose one of the choices offered, then try again. Nothing was started.")
    try:
        validate_scene_code(payload.scene_code)
        validate_steps(payload.steps)
    except SceneValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _pat_blocked_media_shape(kind: str, pipeline: object) -> str | None:
    """FIX42-C: media-job shapes a PAT must not start (create and
    retry share this, the fetch_url FIX33-D/FIX35-D precedent).

    fetch_url runs the downloader subprocess; motion executes
    caller scene code in a subprocess (the code-run precedent);
    audiobook voices up to 200 chapters / 200k chars span by
    span and a pipeline runs up to 50 engine stages (the
    podcast-render / media-graph precedents); video/music
    generation spends a provider and pairs a caller-chosen
    provider_base_url with the server env key when no per-job
    key is sent, so a leaked token could harvest that key at
    its own server (the FIX9-SEC credential-destination
    precedent). Single-call kinds (tts/dub/transcribe/image/
    local_edit/storyboard) stay ordinary admin-lite."""
    if kind == "fetch_url":
        return ("An API token cannot save media from a "
                "link — the owner does that in a signed-in "
                "session.")
    if kind == "motion":
        return ("An API token cannot render a motion scene — "
                "the owner does that in a signed-in session.")
    if kind == "audiobook":
        return ("An API token cannot render an audiobook — "
                "the owner does that in a signed-in session.")
    if kind in ("video", "music"):
        return ("An API token cannot start video or music "
                "generation — the owner does that in a "
                "signed-in session.")
    if pipeline:
        return ("An API token cannot run a media pipeline — "
                "the owner does that in a signed-in session.")
    return None


async def _resolve_gallery_code(db, code, user_id):
    """H4: the gallery shows a job code (mj-…), and the panels
    tell the user to copy that code to transcribe or edit the
    result — but the engines need the result file's own id.
    Translate an owned job code to its result file id here, at
    create, so the stored input is the real file. A code that
    is not a job code passes through unchanged."""
    if not isinstance(code, str) or not code.startswith("mj-"):
        return code
    job = await db.get(MediaJob, code)
    if job is None or job.user_id != user_id:
        return code
    result = loads_or(job.result_json, {})
    media_id = result.get("media_id") if isinstance(result, dict) else None
    return media_id if isinstance(media_id, str) and media_id else code


def _require_gallery_file(code, user_id, want_kind, what):
    """H4: a wrong code used to start a job that then failed
    with a generic message. Refuse plainly at create instead."""
    from .media_routes import load_media_attachment

    attachment = load_media_attachment(
        code or "", user_id=user_id, require_owner=False)
    if attachment is None:
        raise HTTPException(
            status_code=422,
            detail=f"That code does not match {what} in your "
                   "gallery. Copy the code shown under the "
                   "result, then try again. Nothing was started.")
    if want_kind and attachment.kind != want_kind:
        raise HTTPException(
            status_code=422,
            detail=f"That code is for a {attachment.kind} file, "
                   f"but this needs {what}. Nothing was started.")
    return attachment


@router.post("/media-jobs", status_code=202)
async def create_media_job(payload: MediaJobIn, background_tasks: BackgroundTasks,
                           request: Request,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    # FIX33-D/FIX42-C: session-only media shapes for a PAT
    # (see _pat_blocked_media_shape); other media kinds stay
    # ordinary admin-lite.
    blocked = _pat_blocked_media_shape(payload.kind, payload.pipeline)
    if blocked:
        from ..account_security import request_is_pat

        if request_is_pat(request):
            raise HTTPException(status_code=403, detail=blocked)
    _validate_job_bounds(payload)
    if payload.kind not in JOB_KINDS:
        raise HTTPException(status_code=422, detail=(
                        "That kind of media job is not known here. "
                        "Choose one of the kinds offered — a picture, "
                        "speech, a transcript, an audiobook, a video, "
                        "music, or an edit — then try again. "
                        "Nothing was started."))
    if payload.kind == "transcribe" and not payload.media_id:
        raise HTTPException(status_code=422, detail="Choose the audio or video to transcribe first.")
    if payload.kind in ("video_frames", "video_summary") and not payload.media_id:
        raise HTTPException(status_code=422, detail="Choose the video first.")
    if payload.kind in ("transcribe", "video_frames", "video_summary"):
        payload.media_id = await _resolve_gallery_code(
            db, payload.media_id, user.id)
        _require_gallery_file(
            payload.media_id, user.id,
            "audio" if payload.kind == "transcribe" else "video",
            "a recording" if payload.kind == "transcribe" else "a video")
    if payload.kind == "local_edit":
        if payload.media_id:
            payload.media_id = await _resolve_gallery_code(
                db, payload.media_id, user.id)
        if payload.media_ids:
            payload.media_ids = [
                await _resolve_gallery_code(db, code, user.id)
                for code in payload.media_ids]
    if payload.kind in ("tts", "dub") and not (payload.text or "").strip():
        raise HTTPException(status_code=422, detail="Write the words to speak first.")
    if payload.kind == "audiobook" and not (payload.text or "").strip() \
            and not payload.chapters:
        raise HTTPException(status_code=422, detail="Add the book text or chapters first.")
    if payload.kind == "image" and not (payload.prompt or "").strip():
        raise HTTPException(status_code=422, detail="Describe the image first, then try again. Nothing was started.")
    if payload.kind == "motion":
        _validate_motion_payload(payload)
    if payload.kind == "local_edit":
        # Honest unavailable + bad options synchronously (422), not a
        # job that fails later: no ffmpeg / unknown edit / wrong
        # files = no job.
        from ..local_media_edit import LocalEditError, capabilities, validate_operation

        media_ids = payload.media_ids or ([payload.media_id] if payload.media_id else [])
        if not payload.operation:
            raise HTTPException(status_code=422, detail="Choose how to edit the file first, then try again. Nothing was started.")
        if not media_ids:
            raise HTTPException(status_code=422, detail="Choose the audio or video file to edit first, then try again. Nothing was started.")
        if not capabilities()["available"]:
            raise HTTPException(
                status_code=422,
                detail="ffmpeg is not installed on this computer, so local "
                       "video/audio editing is unavailable here. Install "
                       "ffmpeg to enable it; nothing was sent anywhere.")
        try:
            validate_operation(payload.operation, payload.edit_options, len(media_ids))
            _load_edit_inputs(list(media_ids), payload.operation, user.id)
        except (LocalEditError, RuntimeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.kind == "fetch_url":
        from ..media_fetch import FetchError, capabilities as _fcaps
        from ..media_fetch import validate_fetch, validate_fetch_url

        if not (payload.url or "").strip():
            raise HTTPException(status_code=422, detail="Paste the link first, then try again. Nothing was started.")
        if not _fcaps()["available"]:
            raise HTTPException(status_code=422, detail=_fcaps()["note"])
        try:
            validate_fetch(payload.fetch_mode, payload.max_height)
            await asyncio.to_thread(validate_fetch_url, payload.url)
        except FetchError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.kind == "storyboard_video":
        from ..storyboard_video import StoryboardError
        from ..storyboard_video import capabilities as _scaps
        from ..storyboard_video import validate_scenes

        if not _scaps()["available"]:
            raise HTTPException(status_code=422, detail=_scaps()["note"])
        try:
            validate_scenes(payload.scenes or [])
        except StoryboardError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.kind in ("video", "music"):
        if not (payload.prompt or "").strip():
            raise HTTPException(
                status_code=422,
                detail=f"Describe the {payload.kind} first, then try "
                       "again. Nothing was started.")
        # Honest unavailable, synchronously: no provider/key = no job.
        from .. import media_gen

        try:
            media_gen.resolve_config(
                payload.kind, base_url=payload.provider_base_url,
                api_key=payload.api_key, model=payload.model)
        except media_gen.MediaGenUnavailable as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.pipeline is not None:
        from ..media_pipeline.stages import validate_pipeline
        errs = validate_pipeline(payload.pipeline)
        if errs:
            raise HTTPException(status_code=422, detail=errs[0]["message"])
    if payload.kind in ("clone", "voice_clone", "faceswap"):
        raise HTTPException(status_code=422, detail="That kind of media job is not offered in Sangam. Choose one of the kinds offered, then try again. Nothing was started.")
    stored_input = payload.model_dump()
    # P8-MEDIA-1: a per-job provider key is never persisted. It rides
    # only in the background-task closure below.
    job_api_key = stored_input.pop("api_key", None)
    job = MediaJob(
        id=f"mj-{uuid.uuid4().hex[:12]}",
        user_id=user.id,
        kind=payload.kind,
        input_json=json.dumps(stored_input),
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    # Framework background tasks (not a bare create_task): Starlette
    # runs these after the response, and they reliably execute under
    # TestClient as well as uvicorn.
    background_tasks.add_task(_execute_media_job, job.id, user.id,
                              api_key=job_api_key)
    return _job_out(job)


@router.get("/media-gen/status")
async def media_gen_status_route(user=Depends(get_current_user)):
    """P8-MEDIA-1: honest video/music provider availability for the UI."""
    from ..media_gen import media_gen_status

    return media_gen_status()


@router.get("/media-edit/capabilities")
async def media_edit_capabilities_route(user=Depends(get_current_user)):
    """P16-CAPABILITY: honest local-edit availability for the UI."""
    from ..local_media_edit import capabilities
    from ..media_fetch import capabilities as fetch_capabilities
    from ..storyboard_video import capabilities as storyboard_capabilities

    return {**capabilities(), "fetch_url": fetch_capabilities(),
            "storyboard_video": storyboard_capabilities()}


# Plain words the gallery cards show (kindLabel/statusLabel in
# media.js); searching them must match, like /media-history (RQ-D).
_PLAIN_KIND_WORDS = {
    "tts": "text to speech", "dub": "voice a script",
    "transcribe": "transcribe audio", "image": "generate image",
    "video": "generate video", "music": "generate music",
    "audiobook": "audiobook", "motion": "motion video",
    "video_frames": "video frames", "video_summary": "video summary",
    "local_edit": "edit on this computer",
    "fetch_url": "save from a link",
    "storyboard_video": "storyboard film",
}
_PLAIN_STATUS_WORDS = {
    "pending": "waiting", "running": "working",
    "awaiting_approval": "waiting for your approval",
    "succeeded": "done", "failed": "failed", "cancelled": "cancelled",
}


@router.get("/media-jobs")
async def list_media_jobs(  # noqa: PLR0912,PLR0913,PLR0915,PLR0917
        limit: int = 100, offset: int = 0, q: str = "",
        staged_only: bool = False,
        db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    # FIX31-C: light list. The three list consumers (media, studio,
    # motion) read id/kind/status/error, input.pipeline (presence
    # only, to spot pipeline jobs), and result text (sliced to 300
    # chars) / url / mime_type / operation_label / note / images[].url
    # / pipeline_state — but every row hauled and parsed input_json
    # and result_json whole (prompts, transcripts, blobs; 100 jobs
    # in the bench: 15.2 MB payload). Those fields are extracted in
    # SQL; corrupt or non-object input/result degrade to {} exactly
    # as loads_or did, missing keys stay missing (the json_type
    # companion distinguishes missing from explicit null), and the
    # detail route still returns the whole record.
    def _field(col, path, expr=None):
        value = expr if expr is not None else func.json_extract(col, path)
        return case(
            (func.json_valid(col) == 1,
             case((func.json_type(col) == "object", value),
                  else_=None)),
            else_=None)

    def _field_type(col, path):
        return _field(col, path, func.json_type(col, path))

    inp, res = MediaJob.input_json, MediaJob.result_json
    images = literal_column(
        "CASE WHEN json_valid(media_jobs.result_json) = 1 "
        "AND json_type(media_jobs.result_json, '$.images') = 'array' "
        "THEN (SELECT json_group_array(json_object('url', "
        "CASE WHEN im.type = 'object' "
        "THEN json_extract(im.value, '$.url') END)) "
        "FROM json_each(media_jobs.result_json, '$.images') im) "
        "ELSE NULL END")
    result_fields = ("media_id", "url", "mime_type", "operation_label", "note",
                     "pipeline_state")
    # Round S-B: gallery cards showed only the kind and status —
    # two image jobs were indistinguishable, and "Approve and
    # continue" asked for approval of an unnamed job. A short
    # title head (the words the user typed) rides along, plus
    # the full result-text length so a cut transcript can say
    # it is cut instead of ending mid-sentence in silence.
    title_fields = ("title", "prompt", "text", "url", "operation")
    # Round T-C: the gallery silently stopped at the newest 100
    # jobs — older work was unreachable and unsearchable as a
    # card (search found its name but no card to act on). Page
    # with limit/offset, report the exact total, and let q
    # search every job server-side (prompt/title words, kind
    # and status in plain words, or the gallery code).
    page_limit = max(1, min(limit, 500))
    page_offset = min(max(0, offset), 100_000_000)
    where = [MediaJob.user_id == user.id]
    if staged_only:
        where.append(_field_type(inp, "$.pipeline").is_not(None))
    needle = q.strip().lower()
    if needle:
        if len(needle) > 200:
            raise HTTPException(
                status_code=422,
                detail="That search is too long (200 characters "
                       "at most). Shorten it, then try again.")
        esc = needle.replace("\\", "\\\\").replace("%", "\\%") \
            .replace("_", "\\_")
        like = f"%{esc}%"
        match = [
            func.lower(MediaJob.id).like(like, escape="\\"),
            func.lower(MediaJob.kind).like(like, escape="\\"),
            func.lower(MediaJob.status).like(like, escape="\\"),
        ]
        match += [func.lower(func.coalesce(
            _field(inp, f"$.{name}"), "")).like(like, escape="\\")
            for name in title_fields]
        kinds = [k for k, words in _PLAIN_KIND_WORDS.items()
                 if needle in words]
        if kinds:
            match.append(MediaJob.kind.in_(kinds))
        statuses = [k for k, words in _PLAIN_STATUS_WORDS.items()
                    if needle in words]
        if needle == "working":
            statuses += ["pending", "running"]
        if statuses:
            match.append(MediaJob.status.in_(sorted(set(statuses))))
        where.append(or_(*match))
    total = await db.scalar(
        select(func.count()).select_from(MediaJob).where(*where)) or 0
    rows = (await db.execute(
        select(
            MediaJob.id, MediaJob.kind, MediaJob.status, MediaJob.error,
            MediaJob.created_at, MediaJob.updated_at,
            _field_type(inp, "$.pipeline").label("pipeline_type"),
            _field(inp, "$.pipeline").label("pipeline"),
            *[_field_type(inp, f"$.{name}").label(f"in_{name}_type")
              for name in title_fields],
            *[_field(inp, f"$.{name}",
                     func.substr(func.json_extract(inp, f"$.{name}"),
                                 1, 161)).label(f"in_{name}")
              for name in title_fields],
            _field_type(res, "$.text").label("text_type"),
            _field(res, "$.text",
                   func.substr(func.json_extract(res, "$.text"), 1, 301)
                   ).label("text_head"),
            _field(res, "$.text",
                   func.length(func.json_extract(res, "$.text"))
                   ).label("text_length"),
            _field_type(res, "$.images").label("images_type"),
            images.label("images"),
            *[_field_type(res, f"$.{name}").label(f"{name}_type")
              for name in result_fields],
            *[_field(res, f"$.{name}").label(name)
              for name in result_fields],
        )
        .where(*where)
        # Round T-C: id breaks created-at ties so pages never
        # repeat or skip a job (seeded/bulk jobs share a second).
        .order_by(desc(MediaJob.created_at), desc(MediaJob.id))
        .limit(page_limit).offset(page_offset)
    )).all()

    def _value(raw, raw_type):
        if raw_type in ("object", "array") and isinstance(raw, str):
            try:
                return json.loads(raw)
            except ValueError:
                return None
        return raw

    jobs = []
    for row in rows:
        job_input = {}
        if row.pipeline_type is not None:
            job_input["pipeline"] = _value(row.pipeline,
                                           row.pipeline_type)
        result = {}
        if row.text_type is not None:
            result["text"] = row.text_head
            if row.text_type == "text" and row.text_length is not None:
                result["text_truncated"] = row.text_length > 300
                result["text_length"] = row.text_length
        title = ""
        for name in title_fields:
            if getattr(row, f"in_{name}_type") == "text":
                value = str(getattr(row, f"in_{name}") or "").strip()
                if value:
                    title = value[:160]
                    break
        for name in result_fields:
            raw_type = getattr(row, f"{name}_type")
            if raw_type is not None:
                result[name] = _value(getattr(row, name), raw_type)
        if row.images_type is not None:
            result["images"] = _value(row.images, "array") \
                if row.images_type == "array" else None
        jobs.append({
            "id": row.id, "kind": row.kind, "status": row.status,
            "title": title,
            "input": job_input, "result": result, "error": row.error,
            "created_at": row.created_at.isoformat()
            if row.created_at else None,
            "updated_at": row.updated_at.isoformat()
            if row.updated_at else None,
        })
    return {"jobs": jobs, "total": total, "limit": page_limit,
            "offset": page_offset,
            "has_more": page_offset + len(jobs) < total}


@router.get("/media-jobs/{job_id}")
async def get_media_job(job_id: str, request: Request = None,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    # P41-PERF: the studio watcher polls this every 2 s; unchanged
    # job state revalidates to 304/0 B (result_json can be large).
    # FIX45-D: fingerprint from light columns first — the old path
    # hauled input/result whole, parsed both, re-serialised and
    # hashed the body on every tick to earn the 304 (2 MB result
    # in the bench: ~129 ms, 6.3 MB peak, per unchanged poll).
    # Every writer bumps updated_at; length + head/tail of each
    # heavy column ride along. A changed poll serves _job_out
    # whole, byte-identical.
    etag = None
    if request is not None:
        light = (await db.execute(select(
            MediaJob.id, MediaJob.kind, MediaJob.status,
            MediaJob.error, MediaJob.created_at, MediaJob.updated_at,
            func.length(func.coalesce(MediaJob.input_json, "")),
            func.substr(MediaJob.input_json, 1, 128),
            func.substr(MediaJob.input_json, -128),
            func.length(func.coalesce(MediaJob.result_json, "")),
            func.substr(MediaJob.result_json, 1, 128),
            func.substr(MediaJob.result_json, -128)).where(
            MediaJob.id == job_id,
            MediaJob.user_id == user.id))).one_or_none()
        if light is None:
            raise HTTPException(
                status_code=404, detail="That media job could not be found. It may have been deleted.")
        etag = light_fingerprint_etag(light)
        unchanged = not_modified(request, etag)
        if unchanged is not None:
            return unchanged
    job = await db.get(MediaJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="That media job could not be found. It may have been deleted.")
    return conditional_json(request, _job_out(job), etag=etag)


@router.post("/media-jobs/{job_id}/approve")
async def approve_media_job(job_id: str, background_tasks: BackgroundTasks,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Resume a checkpoint-paused pipeline job (the media stage pipeline pattern).

    Each approve counts as a revision of the paused stage; exceeding
    that stage's max_revisions fails the job instead of resuming.

    P35-AUTO-AGENT: approval applies exactly once. The old
    check-then-act (read awaiting_approval, write running, queue
    the executor) let two concurrent approvals both resume the job
    (duplicate spend/work). The transition is now a conditional
    update carrying the new revision count — only the winner queues
    the executor; the loser gets a plain 409. A corrupt revision
    count / max_revisions (hand-edited row) fails closed with a
    named 422 instead of crashing (500) or resuming unbounded.
    """
    job = await db.get(MediaJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="That media job could not be found. It may have been deleted.")
    if job.status != "awaiting_approval":
        raise HTTPException(
            status_code=409,
            detail="That job is not waiting for your approval, so "
                   "it cannot be approved now. Nothing was changed.")
    # D-STAB6-3: a corrupt result/input means the paused stage is
    # unknowable — resuming from stage None would be guessing, so
    # this one call fails with a named 422, not a 500.
    result = loads_or(job.result_json, None)
    if not isinstance(result, dict):
        raise HTTPException(
            status_code=422,
            detail="That job's saved progress could not be read, so it cannot be resumed safely. Start the job again instead. Nothing was changed.")
    state = result.get("pipeline_state") or {}
    if not isinstance(state, dict):
        raise HTTPException(
            status_code=422,
            detail="That job's saved progress could not be read, so it cannot be resumed safely. Start the job again instead. Nothing was changed.")
    paused = state.get("paused_at_stage")
    inp = loads_or(job.input_json, None)
    if not isinstance(inp, dict):
        raise HTTPException(
            status_code=422,
            detail="That job's saved progress could not be read, so it cannot be resumed safely. Start the job again instead. Nothing was changed.")
    stages = (inp.get("pipeline") or {}).get("stages") or []
    stage = next((s for s in stages
                  if isinstance(s, dict) and s.get("name") == paused),
                 None)
    revisions_raw = state.get("revisions") or {}
    if not isinstance(revisions_raw, dict):
        raise HTTPException(
            status_code=422,
            detail="That job's saved progress could not be read, so it cannot be resumed safely. Start the job again instead. Nothing was changed.")
    revisions = dict(revisions_raw)

    def _count(value, label):
        if isinstance(value, bool) or not isinstance(value, int) \
                or value < 0:
            raise HTTPException(
                status_code=422,
                detail="That job's saved progress could not be read, so "
                       "it cannot be resumed safely. Start the job again instead. Nothing was changed.")
        return value

    count = _count(revisions.get(paused, 0), "revision count") + 1
    if stage is not None:
        max_revisions = _count(stage.get("max_revisions", 3),
                               "max_revisions")
        if count > max_revisions:
            failed = await db.execute(
                update(MediaJob)
                .where(MediaJob.id == job_id,
                       MediaJob.user_id == user.id,
                       MediaJob.status == "awaiting_approval")
                .values(status="failed",
                        # RAF-D: raw max_revisions jargon reached
                        # the gallery as the failure reason.
                        error=("This creation was changed too many "
                               f"times (at most {max_revisions} "
                               "revisions), so it stopped. Start "
                               "it again to keep going."),
                        updated_at=datetime.now(UTC)))
            if not failed.rowcount:
                await db.rollback()
                raise HTTPException(
                    status_code=409,
                    detail="That job was already decided, so it cannot be "
                           "decided again. Nothing was changed.")
            await db.commit()
            job = await db.get(MediaJob, job_id)
            return _job_out(job)
    revisions[paused] = count
    state["revisions"] = revisions
    result["pipeline_state"] = state
    claimed = await db.execute(
        update(MediaJob)
        .where(MediaJob.id == job_id,
               MediaJob.user_id == user.id,
               MediaJob.status == "awaiting_approval")
        .values(status="running",
                result_json=json.dumps(result),
                updated_at=datetime.now(UTC)))
    if not claimed.rowcount:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="That job was already decided, so it cannot be "
                   "decided again. Nothing was changed.")
    await db.commit()
    job = await db.get(MediaJob, job_id)
    background_tasks.add_task(_execute_media_job, job_id, user.id)
    return _job_out(job)


@router.post("/media-jobs/{job_id}/cancel")
async def cancel_media_job(job_id: str, db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Request a cooperative stop of a media job (SG-0429).

    A running job stops after its current stage/span, keeps completed
    work, and becomes ``cancelled`` (D-R4). A pending or
    checkpoint-paused (``awaiting_approval``) job has no worker
    active, so it is marked cancelled immediately. Another account
    gets 404; a terminal job gets 409. ``cancel_requested`` is True
    whenever the request was accepted; poll the job for the terminal
    ``cancelled`` state.
    """
    job = await db.get(MediaJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="That media job could not be found. It may have been deleted.")
    if job.status in ("succeeded", "failed", "cancelled"):
        # FIX11-PERF: a flag that raced the settle must not linger
        # in the registry forever.
        _clear_media_job_cancel(job.id)
        raise HTTPException(status_code=409, detail="That job has already finished, so it cannot be cancelled now. Nothing was changed.")
    if job.status == "running":
        request_media_job_cancel(job.id)
        # Re-read: if the executor settled between our read and the
        # flag, its settle already cleared flags — ours would leak
        # and answer "cancel requested" for a finished job.
        await db.refresh(job)
        if job.status in ("succeeded", "failed", "cancelled"):
            _clear_media_job_cancel(job.id)
            raise HTTPException(
                status_code=409,
                detail="That job has already finished, so it cannot be cancelled now. Nothing was changed.")
        return {**_job_out(job), "cancel_requested": True}
    # P36-STRESS: conditional transition, the approve sibling. The
    # old check-then-write let a concurrent approve win (running +
    # executor queued) and then this write clobbered the job to
    # cancelled while the executor still ran and overwrote the
    # terminal state — cancel silently lost, spend duplicated.
    # Only the transition from the exact status read here wins; a
    # loser re-reads and answers for the state that actually won.
    cancelled = await db.execute(
        update(MediaJob)
        .where(MediaJob.id == job_id,
               MediaJob.user_id == user.id,
               MediaJob.status == job.status)
        .values(status="cancelled",
                updated_at=datetime.now(UTC)))
    if not cancelled.rowcount:
        await db.rollback()
        job = await db.get(MediaJob, job_id)
        if not job or job.user_id != user.id:
            raise HTTPException(status_code=404, detail="That media job could not be found. It may have been deleted.")
        if job.status == "running":
            request_media_job_cancel(job.id)
            return {**_job_out(job), "cancel_requested": True}
        if job.status in ("succeeded", "failed", "cancelled"):
            raise HTTPException(
                status_code=409,
                detail="That job has already finished, so it cannot be cancelled now. Nothing was changed.")
        # Still pending/awaiting under a different read: retry the
        # conditional transition once from the fresh status.
        cancelled = await db.execute(
            update(MediaJob)
            .where(MediaJob.id == job_id,
                   MediaJob.user_id == user.id,
                   MediaJob.status == job.status)
            .values(status="cancelled",
                    updated_at=datetime.now(UTC)))
        if not cancelled.rowcount:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="That job changed just now, so it was not cancelled. Check it, then try again if you still want to cancel it.")
    await db.commit()
    job = await db.get(MediaJob, job_id)
    try:
        run_store.transition(job.id, RunState.CANCELLED)
    except Exception:  # noqa: BLE001 — mirror is best-effort
        pass
    return {**_job_out(job), "cancel_requested": True}


@router.delete("/media-jobs/{job_id}")
async def delete_media_job(job_id: str, db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """H4: remove a finished job from the gallery, with Undo.

    Only a finished job can be deleted — a waiting/running/
    approval-paused job must be cancelled first, so delete can
    never orphan a worker or spend. The result file stays on
    this computer; only the gallery card goes, and Undo brings
    the card back."""
    job = await db.get(MediaJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="That media job could not be found. It may have been deleted.")
    if job.status not in ("succeeded", "failed", "cancelled"):
        raise HTTPException(
            status_code=409,
            detail="That job has not finished, so it cannot be "
                   "deleted yet. Cancel it first, then delete it. "
                   "Nothing was changed.")
    from ..undo_journal import journal_add, media_job_snapshot
    entry = await journal_add(
        db, user.id, action="delete_media_job",
        surface="create.media",
        label="Deleted a media job from the gallery",
        inverse_kind="media_job_restore",
        payload={"mode": "recreate", "job_id": job.id,
                 "job": media_job_snapshot(job)},
        actor="user")
    await db.delete(job)
    await db.commit()
    out = {"ok": True}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.post("/media-jobs/{job_id}/retry", status_code=202)
async def retry_media_job(job_id: str, background_tasks: BackgroundTasks,
                          request: Request = None,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Start a fresh attempt of a failed or cancelled media job (SG-0379, D-CR-11).

    The original row stays as the failed/cancelled record — never mutated,
    never deleted. The retry is a new job with the same kind+input, run by
    the same background worker as a fresh create. Another account gets 404;
    a job that is not failed or cancelled gets 409.
    """
    job = await db.get(MediaJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="That media job could not be found. It may have been deleted.")
    if job.status not in ("failed", "cancelled"):
        raise HTTPException(status_code=409, detail="Only a job that did not finish, or one you cancelled, can be tried again. Nothing was started.")
    # FIX35-D/FIX42-C: the create guard made these shapes
    # session-only for a PAT, but retry re-ran the same work
    # from the stored input — the same door under another
    # name. Other kinds stay ordinary admin-lite.
    if request is not None:
        stored = loads_or(job.input_json, {})
        blocked = _pat_blocked_media_shape(
            job.kind,
            stored.get("pipeline") if isinstance(stored, dict)
            else None)
        if blocked:
            from ..account_security import request_is_pat

            if request_is_pat(request):
                raise HTTPException(status_code=403, detail=blocked)
    retry = MediaJob(
        id=f"mj-{uuid.uuid4().hex[:12]}",
        user_id=user.id,
        kind=job.kind,
        input_json=job.input_json,
    )
    db.add(retry)
    await db.commit()
    await db.refresh(retry)
    # Framework background tasks (not a bare create_task): Starlette
    # runs these after the response, and they reliably execute under
    # TestClient as well as uvicorn — the same scheduling as create.
    background_tasks.add_task(_execute_media_job, retry.id, user.id)
    return _job_out(retry)
