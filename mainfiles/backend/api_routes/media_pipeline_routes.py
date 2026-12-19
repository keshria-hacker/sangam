"""api_routes/media_pipeline_routes.py — Batch 11 unified media routes.

All routes reuse the shared router + contracts error envelope. No
endpoint here accepts a reference-audio voice, a speaker embedding, a
face image, or a video kind — those requests are rejected (422/404),
and the exclusion tests assert the absence, not just missing UI.

Routes:
  POST /voice/dub            true dubbing (timed segments -> SRT/VTT/ASS)
  POST /voice/tts/chunked    chunked long-form TTS (WAV join)
  POST /voice/audiobook      audiobook plan (+ manifest)
  POST /diagrams/validate    typed-IR validation (erd/sequence/workflow/
                             timeline + architecture)
  POST /diagrams/verify      layout verifier (4px grid, accent, budgets,
                             overlap on computed geometry)
  POST /diagrams/export      standalone HTML+SVG export
  POST /design-systems       design-system contract CRUD (file-backed)
  POST /design-systems/import-markdown  design-guide import + lint
  GET  /design-systems/{id}/export      tokens as CSS / JSON / guide
  POST /design-systems/{id}/critique
  POST /design-systems/{id}/transform   bolder/quieter/distill
  POST /media/graph/validate  node-graph validation
  POST /media/graph/run       node-graph execution via existing engines
  POST /media/overlay         non-destructive SVG overlay render
  POST /media/storyboard      scene plan -> still-image prompts
"""
from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictBool

from ..auth import get_current_user
from ..json_store import atomic_write_text
from ..config import settings
from ..diagram_ir import (
    diagram_density,
    erd_junctions,
    export_html_svg,
    validate_diagram,
    verify_layout,
)
from ..feature_flags import is_enabled
from ..media_pipeline.audio import (
    audiobook_plan,
    fit_script_to_segments,
    label_segments,
    render_ass_word_level,
    render_srt,
    render_vtt,
    validate_segments,
)
from ..media_pipeline.design_markdown import (
    export_contract,
    parse_design_markdown,
)
from ..media_pipeline.design import (
    critique_prototype,
    rebuild_from_css,
    transform_contract,
    validate_contract,
)
from ..media_pipeline.graph import (
    NODE_DEFS,
    execute_graph,
    validate_graph,
)
from ..media_pipeline.overlay import render_overlay_svg, validate_annotations
from ..media_pipeline.storyboard import still_prompts, validate_scene_plan
from backend.run_history import scrub_replay_value
from backend.single_call_once import KeyedIn, PreEffectRefusal, run_create_once
from .common import router


def _require_voice() -> None:
    if not is_enabled("voice"):
        raise HTTPException(status_code=404, detail="Voice is not enabled")


# ---------------------------------------------------------------- true dub

class DubIn(BaseModel):
    segments: list[dict] | None = None
    script: str | None = None
    turns: list[dict] | None = None
    # No reference_audio / voice_clone / speaker_embedding field exists
    # here on purpose: cloning is excluded, and any such field sent by
    # a caller is ignored by Pydantic (not stored, not used).


@router.post("/voice/dub")
async def true_dub(payload: DubIn, user=Depends(get_current_user)):
    """TRUE dubbing, distinct from the media-jobs ``dub`` kind (which
    only voices a script). Timed segments are fitted to a script and
    exported as SRT/VTT/word-level ASS. Timings come from the supplied
    segments only — this route never invents timings, and it does not
    accept source audio for ASR here: upload + transcribe first, then
    pass the timed segments (a future STT engine exposing segments
    will fill them in automatically)."""
    _require_voice()
    if not payload.segments:
        raise HTTPException(
            status_code=422,
            detail="True dubbing needs timed segments [{start, end, text}]. "
                   "Sangam's current STT engines return plain text without "
                   "timings, so segments must be supplied explicitly; "
                   "timings are never invented.")
    errs = validate_segments(payload.segments)
    if errs:
        raise HTTPException(status_code=422, detail=errs[0]["message"])
    segments = payload.segments
    if payload.turns:
        # FIX42-C: wrong-shape turns crashed label_segments
        # (str compared with float) — plain 422, like segments.
        import math

        for turn in payload.turns:
            start = turn.get("start", 0.0)
            end = turn.get("end", float("inf"))
            if isinstance(start, bool) or isinstance(end, bool) \
                    or not isinstance(start, (int, float)) \
                    or not isinstance(end, (int, float)) \
                    or math.isnan(start) or math.isnan(end) \
                    or not isinstance(turn.get("speaker"), str):
                raise HTTPException(
                    status_code=422,
                    detail="each turn needs numeric start/end "
                           "and a speaker name as text")
        segments = label_segments(segments, payload.turns)
    fitted = fit_script_to_segments(segments, payload.script or "")
    return {"segments": fitted, "srt": render_srt(fitted),
            "vtt": render_vtt(fitted), "ass": render_ass_word_level(fitted),
            "diarization": "labels carried from supplied segments/turns only; "
                           "no speaker identity is inferred or cloned"}


class ChunkedTTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    voice: str | None = None
    max_chars: int = Field(default=800, ge=100, le=2000)
    gap_ms: int = Field(default=250, ge=0, le=2000)


@router.post("/voice/tts/chunked")
async def chunked_tts(payload: ChunkedTTSIn, user=Depends(get_current_user)):
    """Chunked long-form TTS; returns joined WAV bytes."""
    _require_voice()
    from ..voice import VoiceError, synthesize_chunked
    try:
        out = synthesize_chunked(payload.text, payload.voice,
                                 max_chars=payload.max_chars, gap_ms=payload.gap_ms)
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return Response(content=out["audio"], media_type=out["mime"],
                    headers={"X-TTS-Chunks": str(len(out["chunks"]))})


class AudiobookIn(BaseModel):
    text: str | None = None
    chapters: list[dict] | None = None
    seed: int = 0


@router.post("/voice/audiobook")
async def audiobook_endpoint(payload: AudiobookIn, user=Depends(get_current_user)):
    """Audiobook plan (chapters/spans/deterministic seeds) + chaptered
    export manifest. Rendering is the media-jobs ``audiobook`` kind;
    this endpoint is the plan step, so a plan can be reviewed before
    any voicing spend."""
    _require_voice()
    if not (payload.text or "").strip() and not payload.chapters:
        raise HTTPException(status_code=422, detail="audiobook needs text or chapters")
    try:
        return audiobook_plan(payload.text or "", seed=payload.seed,
                              chapters=payload.chapters)
    except ValueError as exc:
        # FIX42-C: wrong-shape chapters are a plain 422, not 500.
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------- diagrams

class DiagramValidateIn(BaseModel):
    diagram: dict


@router.post("/diagrams/validate")
async def diagrams_validate(payload: DiagramValidateIn, user=Depends(get_current_user)):
    diags = validate_diagram(payload.diagram)
    extra = {}
    if payload.diagram.get("diagram_type") == "erd":
        extra["junctions"] = erd_junctions(payload.diagram)
    return {"valid": diags == [], "diagnostics": diags, **extra}


class DiagramVerifyIn(BaseModel):
    nodes: list[dict]
    accent: str | None = None
    accents_used: list[str] | None = None
    # D-STAB12-5: canvas (w, h; null skips the clipping check) and
    # background for the contrast check; defaults match verify_layout.
    canvas: list[int] | None = None
    background: str | None = None


@router.post("/diagrams/verify")
async def diagrams_verify(payload: DiagramVerifyIn, user=Depends(get_current_user)):
    kwargs = {}
    if payload.canvas is not None:
        kwargs["canvas"] = tuple(payload.canvas) if len(payload.canvas) == 2 else None
    if payload.background is not None:
        kwargs["background"] = payload.background
    findings = verify_layout(payload.nodes, accent=payload.accent,
                             accents_used=payload.accents_used, **kwargs)
    # D-P344-3: density is an advisory, not a validity failure — it is
    # reported alongside, never folded into `findings`/`valid`.
    return {"valid": findings == [], "findings": findings,
            "density": diagram_density(payload.nodes),
            "note": "Overlap is checked on the supplied computed geometry. "
                    "Mermaid text has no geometry, so its lint stays "
                    "text-only (see POST /diagrams/lint)."}


class DiagramExportIn(BaseModel):
    diagram: dict
    nodes: list[dict] | None = None
    accent: str | None = "#3A7BD5"


@router.post("/diagrams/export")
async def diagrams_export(payload: DiagramExportIn, user=Depends(get_current_user)):
    diags = validate_diagram(payload.diagram)
    if diags:
        raise HTTPException(status_code=422, detail=diags[0]["message"])
    return Response(content=export_html_svg(payload.diagram, payload.nodes,
                                            accent=payload.accent or "#3A7BD5"),
                    media_type="text/html")


# ---------------------------------------------------------------- design

def _design_dir() -> Path:
    d = settings.UPLOAD_DIR / "design-systems"
    d.mkdir(parents=True, exist_ok=True)
    return d


class DesignSystemIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    tokens: dict = Field(default_factory=dict)
    evidence: list[dict] = Field(default_factory=list)
    css_source: str | None = None
    css_source_name: str | None = None


# FIX9-SPEED: a stored contract is bounded on read. The create
# route's body tier is 8 MiB, so 16 MiB is generous headroom; a
# larger file is corrupt/planted and reads as damaged instead of
# loading whole into memory on every list.
_DESIGN_FILE_MAX_BYTES = 16 * 1024 * 1024


def _read_design_file(path: Path):
    with path.open("rb") as fh:
        raw = fh.read(_DESIGN_FILE_MAX_BYTES + 1)
    if len(raw) > _DESIGN_FILE_MAX_BYTES:
        raise ValueError("design system file too large")
    return json.loads(raw.decode("utf-8"))


@router.post("/design-systems")
async def create_design_system(payload: DesignSystemIn, user=Depends(get_current_user)):
    # FIX9-SPEED: CSS rebuild + validate + atomic write off-loop.
    return await asyncio.to_thread(_create_design_system, payload, user)


def _create_design_system(payload: DesignSystemIn, user):
    if payload.css_source:
        contract = rebuild_from_css(payload.css_source,
                                    payload.css_source_name or "css-source",
                                    payload.name)
        # Caller tokens override rebuilt ones group-wise.
        for group, group_tokens in payload.tokens.items():
            contract["tokens"].setdefault(group, {}).update(group_tokens or {})
        contract["evidence"] = (contract.get("evidence") or []) + payload.evidence
    else:
        contract = {"name": payload.name, "version": 1,
                    "tokens": payload.tokens, "evidence": payload.evidence}
    errs = validate_contract(contract)
    if errs:
        raise HTTPException(status_code=422, detail=errs[0]["message"])
    sid = f"{user.id}-{uuid.uuid4().hex[:12]}"
    contract["id"] = sid
    atomic_write_text(_design_dir() / f"{sid}.json", json.dumps(contract))
    return contract


def _load_design_system(sid: str, user) -> dict:
    path = _design_dir() / f"{sid}.json"
    if not sid.startswith(f"{user.id}-") or not path.exists():
        raise HTTPException(status_code=404, detail="Design system not found")
    # P26-PERF/STRESS: a corrupt stored contract degrades plainly,
    # like the list endpoint skipping it — never an unhandled 500.
    try:
        data = _read_design_file(path)
    except (ValueError, OSError, RecursionError) as exc:
        raise HTTPException(
            status_code=422,
            detail="This saved design system is unreadable "
                   "(its stored file is damaged). Create it again.",
        ) from exc
    # P27-PERF: a dict without a usable name is the same damaged
    # store — critique/transform index contract["name"] and used
    # to 500 on it despite the P26 wrong-shape guard.
    if not isinstance(data, dict) or not isinstance(data.get("name"), str):
        raise HTTPException(
            status_code=422,
            detail="This saved design system is unreadable "
                   "(its stored file is damaged). Create it again.")
    return data


@router.get("/design-systems")
async def list_design_systems(user=Depends(get_current_user)):
    # FIX9-SPEED: glob + read + parse of every stored contract
    # ran on the event loop; it is threadpool work now.
    return await asyncio.to_thread(_list_design_systems, user.id)


def _list_design_systems(user_id: str):
    out = []
    for path in sorted(_design_dir().glob(f"{user_id}-*.json")):
        try:
            data = _read_design_file(path)
        except (ValueError, OSError, RecursionError):
            # P27-PERF: deeply-nested stored JSON recurses in the
            # parser; skip it like any other corrupt file.
            continue
        # Wrong-shape entries are the same damaged store the
        # single-load path refuses; never hand them to the UI.
        if isinstance(data, dict) and isinstance(data.get("name"), str):
            out.append(data)
    return {"systems": out}


class ImportGuideIn(BaseModel):
    markdown: str = Field(min_length=1, max_length=262_144)
    name: str | None = Field(default=None, max_length=128)
    save: StrictBool = False  # FIX49-B


@router.post("/design-systems/import-markdown")
async def import_design_guide(payload: ImportGuideIn,
                              user=Depends(get_current_user)):
    """Preview (default) or save a design guide as a contract.

    Preview stores nothing. Saving refuses a guide with error-severity
    findings (unsafe content, no tokens) in plain words; warnings
    (missing sections, low contrast) save with the findings returned.
    """
    return await asyncio.to_thread(
        _import_design_guide, payload, user)


def _import_design_guide(payload, user):
    result = parse_design_markdown(payload.markdown, payload.name)
    if not payload.save:
        return {**result, "saved": False}
    errors = [f for f in result["findings"] if f["severity"] == "error"]
    if errors:
        raise HTTPException(
            status_code=422,
            detail="This design guide was not saved: "
                   + "; ".join(f["message"] for f in errors[:3]))
    contract = result["contract"]
    errs = validate_contract(contract)
    if errs:
        raise HTTPException(status_code=422, detail=errs[0]["message"])
    sid = f"{user.id}-{uuid.uuid4().hex[:12]}"
    contract["id"] = sid
    atomic_write_text(_design_dir() / f"{sid}.json", json.dumps(contract))
    return {**result, "saved": True}


_EXPORT_MEDIA = {"css": ("text/css", "tokens.css"),
                 "json": ("application/json", "tokens.json"),
                 "markdown": ("text/markdown", "DESIGN.md")}


@router.get("/design-systems/{sid}/export")
async def export_design_system(sid: str, format: str = "css",
                               user=Depends(get_current_user)):
    if format not in _EXPORT_MEDIA:
        raise HTTPException(
            status_code=422,
            detail="Choose an export format: css, json or markdown.")
    contract = await asyncio.to_thread(_load_design_system, sid, user)
    media_type, filename = _EXPORT_MEDIA[format]
    return Response(
        content=await asyncio.to_thread(export_contract, contract, format),
        media_type=media_type,
        headers={"Content-Disposition":
                 f'attachment; filename="{filename}"'})


class CritiqueIn(BaseModel):
    html: str = Field(min_length=1)


@router.post("/design-systems/{sid}/critique")
async def critique_design_system(sid: str, payload: CritiqueIn,
                                 user=Depends(get_current_user)):
    contract = await asyncio.to_thread(_load_design_system, sid, user)
    findings = await asyncio.to_thread(
        critique_prototype, payload.html, contract)
    return {"findings": findings, "contract": contract["name"]}


class TransformIn(BaseModel):
    operation: str


@router.post("/design-systems/{sid}/transform")
async def transform_design_system(sid: str, payload: TransformIn,
                                  user=Depends(get_current_user)):
    def _transform():
        contract = _load_design_system(sid, user)
        try:
            out = transform_contract(contract, payload.operation)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        out["contract"]["id"] = sid
        atomic_write_text(_design_dir() / f"{sid}.json",
                          json.dumps(out["contract"]))
        return out

    return await asyncio.to_thread(_transform)


# ---------------------------------------------------------------- graph

class GraphIn(KeyedIn):
    graph: dict


@router.post("/media/graph/validate")
async def graph_validate(payload: GraphIn, user=Depends(get_current_user)):
    errs = validate_graph(payload.graph)
    return {"valid": errs == [], "diagnostics": errs,
            "node_types": sorted(NODE_DEFS),
            "note": "Fixed node registry only: no custom-node code is loaded."}


@router.post("/media/graph/run")
async def graph_run(payload: GraphIn, user=Depends(get_current_user)):
    """Execute a node graph through Sangam's existing engines only.

    Handlers: prompt/style_apply/text_chunk are pure text; tts uses
    the voice engine; image_generate uses the image engine;
    diagram_validate/subtitle_export/design_critique/overlay are the
    pure helpers. A missing engine fails with 503, never a fake.
    """
    from ..image_gen import generate_images
    from ..media_pipeline.audio import chunk_text, render_srt
    from ..voice import VoiceError, synthesize

    def _text(inputs: dict) -> dict:
        return {"text": inputs["text"]}

    def _style(inputs: dict) -> dict:
        from ..image_gen.styles import enhance_prompt
        positive, _neg = enhance_prompt(inputs["text"], inputs.get("style"))
        return {"text": positive}

    def _chunks(inputs: dict) -> dict:
        return {"chunks": [c["text"] for c in chunk_text(inputs["text"])]}

    def _tts(inputs: dict) -> dict:
        try:
            audio, mime = synthesize(inputs["text"])
        except VoiceError as exc:
            raise RuntimeError(str(exc)) from exc
        return {"audio": {"mime": mime, "bytes": len(audio)}}

    def _image(inputs: dict) -> dict:
        atts = generate_images(inputs["prompt"], owner_id=user.id)
        return {"image": [a.model_dump(mode="json") for a in atts]}

    def _diagram(inputs: dict) -> dict:
        diags = validate_diagram(inputs["diagram"])
        return {"diagram": {"valid": diags == [], "diagnostics": diags}}

    def _subtitle(inputs: dict) -> dict:
        return {"text": render_srt(inputs["segments"])}

    def _critique(inputs: dict) -> dict:
        return {"text": json.dumps(critique_prototype(inputs["html"]))}

    def _overlay(inputs: dict) -> dict:
        return {"image": render_overlay_svg(inputs["annotations"])}

    handlers = {"prompt": _text, "style_apply": _style, "text_chunk": _chunks,
                "tts": _tts, "image_generate": _image,
                "diagram_validate": _diagram, "subtitle_export": _subtitle,
                "design_critique": _critique, "overlay": _overlay}
    # P42-AUTO-AGENT: static validation refuses pre-claim; spend
    # nodes (image/TTS engines) reserve the worst case before the
    # claim (image-route precedent: token axis, "image-engine"),
    # a pure graph spends nothing and is never cap-refused.
    errors = validate_graph(payload.graph)
    if errors:
        raise HTTPException(
            status_code=422,
            detail=f"invalid graph: {errors[0]['message']}")
    nodes = payload.graph.get("nodes") or []
    spend = [n for n in nodes if isinstance(n, dict)
             and n.get("type") in ("image_generate", "tts")]
    shown_once: dict = {}

    async def _produce():
        try:
            # FIX14-SPEED: graph nodes run TTS / image generation
            # synchronously; inline execution stalled the event
            # loop (every chat stream) for the whole graph.
            out = await asyncio.to_thread(
                execute_graph, payload.graph, handlers)
        except ValueError as exc:
            raise PreEffectRefusal(422, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(
                status_code=503,
                detail=str(scrub_replay_value(str(exc)))) from exc
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope="media-graph-run", label="media graph run",
        kind="media", key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=json.dumps(payload.graph, default=str)[:8000],
        model_id=("image-engine" if spend else None),
        calls=max(1, len(spend)), output_tokens=1500)


# ---------------------------------------------------------------- overlay/storyboard

class OverlayIn(BaseModel):
    annotations: list[dict]
    width: int = Field(default=1000, ge=1, le=4000)
    height: int = Field(default=1000, ge=1, le=4000)
    accent: str = "#3A7BD5"


@router.post("/media/overlay")
async def overlay_endpoint(payload: OverlayIn, user=Depends(get_current_user)):
    errs = validate_annotations(payload.annotations)
    if errs:
        raise HTTPException(status_code=422, detail=errs[0]["message"])
    return {"svg": render_overlay_svg(payload.annotations, payload.width,
                                      payload.height, payload.accent),
            "note": "Non-destructive overlay: the source image is untouched."}


class StoryboardIn(BaseModel):
    plan: dict


@router.post("/media/storyboard")
async def storyboard_endpoint(payload: StoryboardIn, user=Depends(get_current_user)):
    errs = validate_scene_plan(payload.plan)
    if errs:
        raise HTTPException(status_code=422, detail=errs[0]["message"])
    return {"stills": still_prompts(payload.plan),
            "note": "Still-image prompts only: no video or motion is rendered."}
