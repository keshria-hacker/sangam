"""api_routes/code_graph_routes.py — code-graph check/query/export endpoints.

Parent wiring: import this module from api.py (it registers onto the
shared router from .common, like the other route modules); no api.py
edit is made by the code-graph worker.

Endpoints (all read-only, filesystem-rooted, no DB dependency):
  GET /knowledge/graph/check   fingerprint drift vs the cached graph
  GET /code-graph/export       ?format=json|html (graph export)
  GET /code-graph/find-code    ?q=&top_k=
  GET /code-graph/file-api     ?file=
  GET /code-graph/find-all     ?pattern=
  GET /code-graph/repo-map
  GET /code-graph/trace        ?symbol=&direction=&depth=
  GET /code-graph/affected     ?symbol=
  GET /code-graph/diagram      architecture diagram IR from the graph

``root`` (optional, workspace-relative subdirectory) scopes the graph;
paths escaping the workspace root are rejected.

P38-AUTO-AGENT: tour notes (up to 10 model calls + a saved Library
document) and domain labels (one model call on a GET) were
single-call spend paths with no idempotency key and no global
budget reservation; both now reserve worst case before claiming
the intent, notes/labels secret-scrubbed before storage or return.
Explain-change is deterministic (no spend): bounded, never claimed
— a replayed explanation of a changed graph would be stale truth.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections import OrderedDict
from pathlib import Path

from backend.architecture_diagnosis import diagnose_architecture
from backend.code_graph import probe_fingerprint
from backend.database import get_db
from backend.diagram_story import pr_walkthrough
from backend.graph_teaching import (
    build_tour,
    compute_domains,
    domain_payload,
    review_graph,
    tour_markdown,
)
from backend.models import UploadedFile as UserFile
from fastapi import Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..code_graph import (
    cached_graph,
    ensure_fresh_graph,
    ensure_fresh_graph_async,
    graph_build_status,
    request_background_build,
)
from ..code_graph_queries import (
    affected,
    check_freshness_tool,
    explain_change,
    export_graph_html,
    export_graph_json,
    file_api,
    find_all,
    find_code,
    find_orphans,
    impact_analysis,
    repo_map,
    trace_calls,
)
from ..diagram_ir import diagram_from_code_graph, validate_diagram
from ..conditional_json import conditional_body
from ..run_guardrails import clean_client_idempotency_key
from ..run_history import scrub_replay_value
from ..single_call_once import KeyedIn, run_single_call_once
from .common import router


def _resolve_root(root: str | None) -> Path:
    from ..tools.builtin import _get_workspace_root
    base = _get_workspace_root()
    if not root:
        return base
    cand = (base / root).resolve()
    try:
        cand.relative_to(base)
    except ValueError:
        raise ValueError(f"root escapes workspace: {root!r}") from None
    return cand


async def _graph_or_error(root: str | None, request=None):
    """(graph, warning). A failure is RAISED with the pinned error
    envelope (D-STAB7-3), never returned as a bare 200
    ``{"error": ...}`` body: a root escaping the workspace is a 400,
    an unbuildable graph is a 503 with the build warning.

    OPT-1 (D-OPT1-1): the build never runs on the event loop — a
    stale cached graph is served at once while the rebuild runs in
    the background, and a cold build runs in a threadpool. The
    module-level ``ensure_fresh_graph`` name is passed as the
    cold-path builder so test monkeypatching of it keeps working.
    """
    try:
        base = _resolve_root(root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # P51B7-E: every graph GET below built the tree-walk graph
    # when none was cached (ensure_fresh), so a read PAT could
    # trigger that build through export/find-code/… — the
    # /code-graph/files twin P51B5-C closed for one door. A
    # PAT now reads the cached graph only (503 plain when
    # none is built yet); the session path still builds.
    from ..account_security import request_is_pat

    if request is not None and request_is_pat(request):
        graph = cached_graph(base)
        if graph is None:
            raise HTTPException(
                status_code=503,
                detail="code graph not built yet; open Sangam "
                       "once so it can build, then retry")
        return graph, None
    graph, warning = await ensure_fresh_graph_async(base, build_fn=ensure_fresh_graph)
    if graph is None:
        raise HTTPException(
            status_code=503,
            detail=warning or "code graph unavailable",
        )
    return graph, warning


def _raise_for_query_error(result: dict) -> dict:
    """Translate a code-graph query dict at the HTTP boundary
    (D-STAB7-3): the library functions return ``{"error": ...}``
    dicts for agent-tool and internal consumers, which keep that
    shape; a route turns them into the pinned envelope instead of
    returning them as a 200 body. Ambiguous symbol → 422 with the
    candidates in ``error.details``; not found / unresolvable → 404;
    invalid regex / bad direction → 400. A result without ``error``
    passes through untouched.
    """
    message = result.get("error")
    if not message:
        return result
    if message.startswith("Ambiguous symbol:"):
        raise HTTPException(status_code=422, detail={
            "error": message, "candidates": result.get("candidates", []),
        })
    if message.startswith(("Symbol not found:", "Could not resolve:",
                           "No such file in graph:")):
        raise HTTPException(status_code=404, detail=message)
    raise HTTPException(status_code=400, detail=message)


async def _conditional(request, payload):
    """FIX8-PERF: large graph payloads (domains ~7 MB, export
    ~6.4 MB on this repo) answer 304/0 B on a matching
    X-Sangam-If-None-Match, and the canonical serialisation runs
    off the event loop. Direct callers (request=None) keep the
    plain dict, the conditional_json precedent."""
    if request is None or not isinstance(payload, (dict, list)):
        return payload
    body = await run_in_threadpool(
        lambda: json.dumps(payload, sort_keys=True,
                           ensure_ascii=False, allow_nan=False,
                           separators=(",", ":")).encode())
    return conditional_body(request, body)


# FIX9-SPEED: deterministic graph payloads (domains/export/
# orphans/diagnosis) are cached as canonical bytes keyed by the
# graph fingerprint — FIX8's 304 saved the wire but still paid
# the full compute + serialise (~200-380 ms) on every request,
# and a repeat 200 paid it too. The fingerprint carries a
# content hash per file, so a changed tree is a different key
# and never serves stale bytes; review is NOT cached (it
# reports live drift against the tree). Bounded LRU: 8 entries
# / 32 MiB. Single-flight per key so concurrent first requests
# compute once.
_payload_cache: OrderedDict[tuple, bytes] = OrderedDict()
_payload_cache_bytes = 0
_payload_locks: dict[tuple, asyncio.Lock] = {}
_PAYLOAD_CACHE_MAX_ENTRIES = 8
_PAYLOAD_CACHE_MAX_BYTES = 32 * 1024 * 1024


def _graph_cache_key(kind, root, graph, warning, *params):
    identity = json.dumps(
        [graph.get("fingerprint") or {}, graph.get("schema_version"),
         graph.get("extractor_version"), graph.get("stats") or {}],
        sort_keys=True, ensure_ascii=False, default=str).encode()
    return (kind, root or "", hashlib.sha256(identity).hexdigest(),
            warning or "", params)


async def _cached_conditional(request, key, produce):
    """Cached canonical body for a deterministic payload.
    ``produce`` is an async callable returning the payload dict.
    Direct callers (request=None) keep the plain dict."""
    global _payload_cache_bytes  # noqa: PLW0603 — bounded module cache
    if request is None:
        return await produce()
    body = _payload_cache.get(key)
    if body is not None:
        _payload_cache.move_to_end(key)
        return conditional_body(request, body)
    lock = _payload_locks.setdefault(key, asyncio.Lock())
    if len(_payload_locks) > 64:
        # FIX30-BACKEND: never evict a lock with queued waiters
        # (artifact-kv/settings precedent). A holder releasing
        # wakes the waiter but locked() reads False until it runs,
        # so eviction in that window minted a second lock for the
        # same key and two computes ran concurrently.
        for stale in [k for k, v in _payload_locks.items()
                      if k != key and not v.locked()
                      and not getattr(v, "_waiters", None)]:
            del _payload_locks[stale]
    async with lock:
        body = _payload_cache.get(key)
        if body is None:
            payload = await produce()
            body = await run_in_threadpool(
                lambda: json.dumps(payload, sort_keys=True,
                                   ensure_ascii=False, allow_nan=False,
                                   separators=(",", ":")).encode())
            if len(body) <= _PAYLOAD_CACHE_MAX_BYTES:
                # FIX30-BACKEND: subtract any entry being replaced —
                # a concurrent compute landing the same key first
                # otherwise double-counts bytes and the cache
                # permanently under-fills.
                replaced = _payload_cache.get(key)
                if replaced is not None:
                    _payload_cache_bytes -= len(replaced)
                _payload_cache[key] = body
                _payload_cache_bytes += len(body)
                while (len(_payload_cache) > _PAYLOAD_CACHE_MAX_ENTRIES
                       or _payload_cache_bytes
                       > _PAYLOAD_CACHE_MAX_BYTES):
                    _old_key, old_body = _payload_cache.popitem(last=False)
                    _payload_cache_bytes -= len(old_body)
    return conditional_body(request, body)


@router.get("/knowledge/graph/check")
async def graph_check(root: str | None = Query(default=None),
                      user=Depends(get_current_user)):
    """Freshness gate: added/removed/changed/stale of the live tree
    vs the last BUILT graph. This endpoint never rebuilds — it diffs
    against the cached graph (building a baseline only when no graph
    has ever been built for this root), so drift is actually visible
    instead of being rebuilt away before the diff. A root escaping
    the workspace is a 400 and an unbuildable graph a 503 (D-STAB7-3);
    an unreadable tree once a graph exists stays a drift report with
    an ``error`` finding, never a failure (``check_freshness``'s
    contract — the check ran, the tree could not be fingerprinted).
    """
    try:
        base = _resolve_root(root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    graph = cached_graph(base)
    baseline = False
    if graph is None:
        # OPT-1: the baseline build runs off the event loop; the
        # request waits for the (seconds-scale) build, the loop stays
        # free for every other request.
        graph, warning = await asyncio.to_thread(ensure_fresh_graph, base)
        baseline = True
        if graph is None:
            raise HTTPException(
                status_code=503,
                detail=warning or "code graph unavailable",
            )
    drift = await run_in_threadpool(check_freshness_tool, base, graph)
    drift["baseline_built"] = baseline
    return drift


@router.get("/code-graph/status")
async def graph_status(root: str | None = Query(default=None),
                       user=Depends(get_current_user)):
    """Background-build state (OPT-1, D-OPT1-1): ``idle`` (never
    built), ``building`` (with ``files_done``/``files_total``
    progress), ``ready`` or ``failed``. Never starts a build and
    never blocks — poll this while a build runs."""
    try:
        base = _resolve_root(root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return graph_build_status(base)


@router.get("/code-graph/files")
async def graph_files(root: str | None = Query(default=None),
                      user=Depends(get_current_user)):
    """Lightweight file list for clients that only need workspace
    file names (OPT-1, D-OPT1-3) — chat render's file-linking used to
    fetch the whole 7.3 MB export for this. Never blocks: with a
    cached graph it returns the cached list (~25 KB); with no graph
    it triggers a background build and returns ``status: building``
    with an empty list (file-linking is best-effort — no links on
    the first render, links from the next render on)."""
    try:
        base = _resolve_root(root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    graph = cached_graph(base)
    if graph is not None:
        files = sorted(n["path"] for n in graph.get("file_nodes") or [])
        return {"files": files, "count": len(files), "status": "ready",
                "warning": None}
    build = request_background_build(base)
    return {"files": [], "count": 0, "status": "building",
            "warning": None, "build": build}


@router.get("/code-graph/export")
async def graph_export(format: str = Query(default="json"),
                       root: str | None = Query(default=None),
                       user=Depends(get_current_user),
                       request: Request = None):
    """Graph export (closes the Knowledge Export gap: it exported
    memories JSON only). JSON is the directed node/edge dump; HTML is
    a standalone file://-openable viewer with everything inlined."""
    graph, warning = await _graph_or_error(root, request=request)
    if format == "html":
        return HTMLResponse(
            content=await run_in_threadpool(export_graph_html, graph))

    async def _produce():
        out = await run_in_threadpool(export_graph_json, graph)
        out["warning"] = warning
        return out

    return await _cached_conditional(
        request, _graph_cache_key("export", root, graph, warning),
        _produce)


@router.get("/code-graph/find-code")
async def graph_find_code(q: str = Query(min_length=1),
                          top_k: int = Query(default=10, ge=1, le=50),
                          root: str | None = Query(default=None),
                          user=Depends(get_current_user),
                          request: Request = None):
    graph, warning = await _graph_or_error(root, request=request)
    base = _resolve_root(root)
    out = await run_in_threadpool(find_code, graph, q, top_k=top_k, root=base)
    out["warning"] = warning
    return out


@router.get("/code-graph/file-api")
async def graph_file_api(file: str = Query(min_length=1),
                         root: str | None = Query(default=None),
                         user=Depends(get_current_user),
                         request: Request = None):
    graph, _warning = await _graph_or_error(root, request=request)
    return _raise_for_query_error(
        await run_in_threadpool(file_api, graph, file))


@router.get("/code-graph/find-all")
async def graph_find_all(pattern: str = Query(min_length=1),
                         root: str | None = Query(default=None),
                         user=Depends(get_current_user),
                         request: Request = None):
    graph, _warning = await _graph_or_error(root, request=request)
    return _raise_for_query_error(
        await run_in_threadpool(find_all, graph, pattern))


@router.get("/code-graph/repo-map")
async def graph_repo_map(root: str | None = Query(default=None),
                         user=Depends(get_current_user),
                         request: Request = None):
    graph, _warning = await _graph_or_error(root, request=request)
    return await run_in_threadpool(repo_map, graph)


@router.get("/code-graph/trace")
async def graph_trace(symbol: str = Query(min_length=1),
                      direction: str = Query(default="out"),
                      depth: str = Query(default="1"),
                      root: str | None = Query(default=None),
                      user=Depends(get_current_user),
                      request: Request = None):
    # D-STAB7-3 drive-by: a non-integer depth used to raise ValueError
    # → 500; a bad query value is a 400, like a bad direction.
    if depth != "all":
        try:
            depth_parsed = int(depth)
        except ValueError:
            raise HTTPException(
                status_code=400, detail=f"depth must be an integer or 'all', got {depth!r}",
            ) from None
    else:
        depth_parsed = "all"
    graph, _warning = await _graph_or_error(root, request=request)
    return _raise_for_query_error(await run_in_threadpool(
        trace_calls, graph, symbol, direction=direction,
        depth=depth_parsed))


@router.get("/code-graph/affected")
async def graph_affected(symbol: str = Query(min_length=1),
                         root: str | None = Query(default=None),
                         user=Depends(get_current_user),
                         request: Request = None):
    graph, _warning = await _graph_or_error(root, request=request)
    return _raise_for_query_error(
        await run_in_threadpool(affected, graph, symbol))


@router.get("/code-graph/impact")
async def graph_impact(symbol: str = Query(min_length=1),
                       root: str | None = Query(default=None),
                       user=Depends(get_current_user),
                       request: Request = None):
    """Cross-file impact analysis for one symbol (callers, files
    touched, risk note, evidence block)."""
    graph, warning = await _graph_or_error(root, request=request)
    out = _raise_for_query_error(await run_in_threadpool(
        impact_analysis, graph, symbol))
    out["warning"] = warning
    return out


@router.get("/code-graph/blast-radius")
async def graph_blast_radius(file: str = Query(min_length=1),
                             root: str | None = Query(default=None),
                             user=Depends(get_current_user),
                             request: Request = None):
    """Phase 3 P3-15: what depends on one file (callers, caller files,
    tests, layers) — the blast radius shown right after an agent edit.
    Reuses Batch 9's change_impact over the fresh graph."""
    from backend.research.code_memory import change_impact  # noqa: PLC0415 — lazy: research import

    graph, warning = await _graph_or_error(root, request=request)
    out = await run_in_threadpool(change_impact, file, graph)
    symbols = graph.get("symbols") or {}
    caller_files = sorted({(symbols.get(c) or {}).get("file", "")
                           for c in out.get("callers", [])} - {""})
    return {"found": out.get("found", False), "file": file,
            "callers": out.get("callers", []),
            "caller_files": caller_files,
            "tests": out.get("tests", []),
            "layers": out.get("layers", []),
            "warning": warning}


@router.get("/code-graph/orphans")
async def graph_orphans(root: str | None = Query(default=None),
                        user=Depends(get_current_user),
                        request: Request = None):
    """Dead-code candidates: symbols with no caller, not exported,
    not a main entry point. Candidates only — nothing is deleted."""
    graph, warning = await _graph_or_error(root, request=request)

    async def _produce():
        out = await run_in_threadpool(find_orphans, graph)
        out["warning"] = warning
        return out

    return await _cached_conditional(
        request, _graph_cache_key("orphans", root, graph, warning),
        _produce)


class ExplainChangeIn(BaseModel):
    diff: str = Field(max_length=200_000)
    root: str | None = Field(default=None, max_length=500)


@router.post("/code-graph/explain-change")
async def graph_explain_change(payload: ExplainChangeIn,
                               user=Depends(get_current_user),
                               request: Request = None):
    """Explain a unified diff via the graph: files touched, symbols
    in those files, and each mentioned symbol's impact. Read-only
    over the graph; the diff itself is never applied. Per-symbol
    impacts keep their library ``{"error": ...}`` shape — they are
    nested data about one symbol, not this request's failure
    (D-STAB7-3)."""
    graph, warning = await _graph_or_error(payload.root, request=request)
    out = await run_in_threadpool(explain_change, graph, payload.diff)
    out["warning"] = warning
    return out


@router.get("/code-graph/diagram")
async def graph_diagram(root: str | None = Query(default=None),
                        user=Depends(get_current_user),
                        request: Request = None):
    """Architecture diagram IR generated FROM the code graph, so it
    is measured by default (pinned to the workspace git revision
    when the workspace is a git checkout)."""
    graph, warning = await _graph_or_error(root, request=request)
    base = _resolve_root(root)
    def _diagram():
        doc = diagram_from_code_graph(graph, repo_root=base)
        return {"diagram": doc, "validation": validate_diagram(doc),
                "warning": warning}

    return await run_in_threadpool(_diagram)


# ------------------------------------------------- teach-first graph layer
# Phase 3 P3-62 (#71 Understand-Anything, MIT, ideas only): guided
# tours, domain view, graph reviewer. Deterministic-structure /
# LLM-semantics split (D-P62-2): structure is computed from the graph;
# the LLM supplies only plain-English stop notes, and only when the
# caller asks for them. Diff impact is NOT re-built here — /impact,
# /blast-radius, /affected and /explain-change already cover it
# (D-P62-3).

class TourIn(KeyedIn):
    # Q3: strict + extra=forbid — a wrong-typed or unknown field used
    # to be silently coerced/ignored ("yes" -> with_notes=True,
    # max_stops="200", bogus keys dropped) and the full tour ran
    # anyway (>15 s cold). Validation now fails fast with a plain
    # 422 before any graph work; bounds are declared, not clamped
    # after the fact.
    model_config = ConfigDict(extra="forbid", strict=True)

    root: str | None = Field(default=None, max_length=500)
    save: bool = True
    with_notes: bool = False
    model_id: str | None = Field(default=None, max_length=300)
    max_stops: int = Field(default=200, ge=1, le=500)


TOUR_NOTES_BATCH = 12
TOUR_NOTES_MAX_STOPS = 120
# Q3: notes are up to 10 sequential model calls; without a deadline a
# slow local model held the request open unbounded (>15 s observed,
# minutes possible). The whole notes pass is budgeted; partial notes
# are kept and the shortfall is stated, never hidden.
TOUR_NOTES_DEADLINE_S = 45.0


async def _complete_text(model_id: str, prompt: str, db, user_id) -> str | None:
    from backend.llm import stream_completion  # noqa: PLC0415 — lazy: llm import

    try:
        parts: list[str] = []
        async for chunk in stream_completion(
                model_id, [{"role": "user", "content": prompt}], db,
                temperature=0.3, max_tokens=1200, user_id=user_id):
            text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
            if text:
                parts.append(text)
        return "".join(parts).strip() or None
    except Exception:  # noqa: BLE001 — best-effort; caller degrades honestly
        return None


async def _tour_notes(stops: list[dict], model_id: str, db: AsyncSession,
                      user_id: str | None,
                      deadline_s: float = TOUR_NOTES_DEADLINE_S,
                      ) -> tuple[dict[str, str] | None, bool]:
    """Plain-English notes in batches of 12 beyond the old 12-stop cap
    (P3-76, D-P3-76-5c; bounded at 120 stops for cost). Notes are the
    only LLM part (D-P62-2). Any failure returns what was gathered, or
    None when nothing was produced — never invented notes. The
    owner's teaching profile shapes the prompt. Q3: the pass is
    deadline-budgeted; returns ``(notes, timed_out)`` so the caller
    can state a partial result plainly instead of holding the
    request open for every batch."""
    from backend.learn.teaching_profile import (  # noqa: PLC0415
        load_teaching_profile,
        profile_prompt_line,
    )
    from backend.llm import default_model_id  # noqa: PLC0415

    if not model_id:
        model_id = await default_model_id(db, user_id=user_id)
    if not model_id:
        return None, False
    profile = await load_teaching_profile(db, user_id) if user_id else {}
    covered = stops[:TOUR_NOTES_MAX_STOPS]
    notes: dict[str, str] = {}
    deadline = time.monotonic() + deadline_s
    timed_out = False
    for start in range(0, len(covered), TOUR_NOTES_BATCH):
        batch = covered[start:start + TOUR_NOTES_BATCH]
        listed = "\n".join(f"{i + 1}. {s['node']}" for i, s in enumerate(batch))
        prompt = (
            "Write one plain-English sentence for each codebase item below, "
            "explaining what it does in one line a newcomer would understand. "
            f"{profile_prompt_line(profile)} "
            "Reply with exactly one line per item, in order, numbered the same way. "
            "Do not invent behaviour you cannot see from the name and location.\n\n"
            f"{listed}")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            timed_out = True
            break
        try:
            text = await asyncio.wait_for(
                _complete_text(model_id, prompt, db, user_id),
                timeout=remaining)
        except TimeoutError:
            timed_out = True
            break
        if not text:
            break
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or not line[0].isdigit():
                continue
            num, _, rest = line.partition(".")
            try:
                idx = int(num.strip()) - 1
            except ValueError:
                continue
            if 0 <= idx < len(batch) and rest.strip():
                notes[batch[idx]["node"]] = rest.strip()[:300]
    return notes or None, timed_out


@router.post("/code-graph/tour")
async def graph_tour(payload: TourIn,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user),
                     request: Request = None):
    """Guided tour: dependency-ordered walkthrough of the code graph
    (D-P62-4). Stored as a Library document by default — a
    ``Guided tour — <project>.md`` UploadedFile whose extracted text
    is the tour markdown; re-generation records the previous tour's
    document id so tours stay comparable across graph changes."""
    graph, warning = await _graph_or_error(payload.root, request=request)
    base = _resolve_root(payload.root)
    project = base.name or "workspace"
    # Q3: build_tour is CPU work over the whole graph — off the
    # event loop, like the graph build itself (OPT-1).
    tour = await run_in_threadpool(
        build_tour, graph, project=project, max_stops=payload.max_stops)
    # P38: resolve the notes model before the claim so the worst
    # case (one call per 12 stops, capped) reserves against the
    # global budget; no model / no notes = no reservation, but the
    # claim still stops a duplicate tour document.
    resolved_model = None
    if payload.with_notes and tour["stops"]:
        from backend.llm import default_model_id  # noqa: PLC0415

        resolved_model = payload.model_id or await default_model_id(
            db, user_id=user.id)
    covered = min(len(tour["stops"]), TOUR_NOTES_MAX_STOPS)
    notes_calls = -(-covered // TOUR_NOTES_BATCH) if covered else 1

    async def _produce():
        return await _tour_produce(
            payload, graph, tour, project, warning, db, user,
            resolved_model)

    return await run_single_call_once(
        user.id, scope="code-graph-tour", label="guided tour",
        kind="code-graph", key=payload.idempotency_key,
        text="\n".join(stop["node"] for stop in
                        tour["stops"][:TOUR_NOTES_BATCH]),
        model_id=resolved_model, calls=notes_calls,
        output_tokens=1200, produce=_produce,
        summary=lambda out: {
            "project": out.get("project"),
            "document_id": out.get("document_id"),
            "previous_document_id": out.get("previous_document_id"),
            "stops": [], "notes_coverage": out.get("notes_coverage"),
            "notes_unavailable_reason":
                out.get("notes_unavailable_reason")})


async def _tour_produce(  # noqa: PLR0913, PLR0917 — route context
        payload, graph, tour, project, warning, db, user,
        resolved_model):
    notes_reason = None
    if payload.with_notes:
        notes, notes_timed_out = await _tour_notes(
            tour["stops"], resolved_model or "", db, user.id)
        if notes:
            # P38: scrub before the tour document is built, so a
            # labelled secret echoed in a note persists nowhere.
            notes = {node: scrub_replay_value(note)
                     for node, note in notes.items()}
        if notes:
            tour = await run_in_threadpool(
                build_tour, graph, project=project, notes=notes,
                max_stops=payload.max_stops)
            if notes_timed_out:
                notes_reason = (
                    "Notes stopped at the time limit — only some stops "
                    "have notes; the rest of the tour is structure-only.")
        elif notes_timed_out:
            notes_reason = (
                "Notes requested but the model did not answer in time — "
                "tour is structure-only.")
        else:
            notes_reason = ("Notes requested but no model produced them — "
                            "tour is structure-only.")
    tour["notes_unavailable_reason"] = tour.get("notes_unavailable_reason") or notes_reason
    tour["notes_coverage"] = {
        "stops": len(tour["stops"]),
        "with_notes": sum(1 for stop in tour["stops"] if stop.get("note")),
        "notes_cap": TOUR_NOTES_MAX_STOPS,
    }
    document_id = None
    previous_document_id = None
    filename = f"Guided tour — {project}.md"
    if payload.save:
        from backend.rag import index_document  # noqa: PLC0415 — lazy: rag import (knowledge_routes precedent)

        previous = (await db.execute(
            select(UserFile).where(
                UserFile.filename == filename,
                UserFile.visible_to(user.id))
            .order_by(UserFile.created_at.desc())
        )).scalars().first()
        if previous is not None:
            previous_document_id = previous.id
        text = tour_markdown(tour, previous_document_id=previous_document_id)
        record = UserFile(
            filename=filename,
            owner_id=user.id,
            stored_path="",
            extension="md",
            size_bytes=len(text.encode("utf-8")),
            extracted_text=text,
        )
        db.add(record)
        await db.commit()
        await db.refresh(record)
        document_id = record.id
        tour["document_id"] = document_id
        tour["previous_document_id"] = previous_document_id
        await run_in_threadpool(index_document, record.id, text, filename)
    tour["warning"] = warning
    return tour


@router.get("/code-graph/domains")
async def graph_domains(  # noqa: PLR0913, PLR0917 — query params + deps
                        root: str | None = Query(default=None, max_length=500),
                        with_labels: bool = Query(default=False),
                        model_id: str | None = Query(default=None, max_length=300),
                        idempotency_key: str | None = Query(
                            default=None, max_length=128),
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user),
                        request: Request = None):
    """Domain view (D-P62-5): structural graph grouped into domains.
    Every domain lists supporting nodes/edges; empty domains are
    never shown. P3-76: ``with_labels=true`` wires the LLM label_fn
    model pass (one batched call); deterministic labels remain the
    fallback and ``label_source`` says which was used. P38: that
    one call reserves worst case + claims the intent; the plain
    deterministic view is never claimed."""
    try:
        idempotency_key = clean_client_idempotency_key(idempotency_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    graph, warning = await _graph_or_error(root, request=request)
    candidates: list = []
    resolved_model = None
    if with_labels:
        candidates = (await run_in_threadpool(
            compute_domains, graph))["domains"]
        from backend.llm import default_model_id  # noqa: PLC0415

        resolved_model = model_id or await default_model_id(
            db, user_id=user.id)

    async def _produce():
        label_fn = None
        labels_reason = None
        if with_labels and not resolved_model:
            labels_reason = "No model available — deterministic labels used."
        elif with_labels and candidates:
            listed = "\n".join(
                f"{i + 1}. {d['id']} ({d['node_count']} nodes: "
                f"{', '.join(d['evidence']['nodes'][:5])})"
                for i, d in enumerate(candidates))
            prompt = (
                "Give each codebase area below a short plain-English domain "
                "label (2-4 words). Reply with exactly one line per item, "
                "numbered the same way, label only.\n\n" + listed)
            text = await _complete_text(
                resolved_model, prompt, db, user.id)
            labels: dict[str, str] = {}
            if text:
                for raw_line in text.splitlines():
                    line = raw_line.strip()
                    if not line or not line[0].isdigit():
                        continue
                    num, _, rest = line.partition(".")
                    try:
                        idx = int(num.strip()) - 1
                    except ValueError:
                        continue
                    if 0 <= idx < len(candidates) and rest.strip():
                        # P38: labels scrubbed before they can ride
                        # into the stored replay or the response.
                        labels[candidates[idx]["id"]] = \
                            scrub_replay_value(rest.strip()[:60])
            if labels:
                def label_fn(candidate, _labels=labels):
                    # Missing model label -> deterministic fallback here,
                    # never "" (empty means decline/drop in compute_domains).
                    return _labels.get(f"{candidate['kind']}:{candidate['key']}") or (
                        candidate["key"] if candidate["kind"] == "directory"
                        else f"{candidate['key']} layer")
            else:
                labels_reason = "Model produced no labels — deterministic labels used."
        def _compute():
            computed = compute_domains(graph, label_fn=label_fn)
            return {"domains": computed["domains"],
                    "view": domain_payload(graph, computed["domains"]),
                    "snapshot": computed["snapshot"],
                    "dropped_empty": computed["dropped_empty"],
                    "labels_reason": labels_reason,
                    "warning": warning}

        return await run_in_threadpool(_compute)

    if not (with_labels and resolved_model and candidates):
        return await _cached_conditional(
            request,
            _graph_cache_key("domains", root, graph, warning,
                             bool(with_labels)),
            _produce)
    return await _conditional(request, await run_single_call_once(
        user.id, scope="code-graph-domain-labels",
        label="domain labels", kind="code-graph",
        key=idempotency_key,
        text="\n".join(d["id"] for d in candidates),
        model_id=resolved_model, calls=1, output_tokens=1200,
        produce=_produce))


@router.get("/code-graph/review")
async def graph_review(root: str | None = Query(default=None),
                       user=Depends(get_current_user),
                       request: Request = None):
    """Graph-reviewer integrity check: dangling edges, orphaned
    nodes, nodes with no source, stale fingerprints. Gaps are
    reported as gaps — an absent edge is never presented as proof of
    no relationship."""
    graph, warning = await _graph_or_error(root, request=request)
    base = _resolve_root(root)
    def _review():
        try:
            _new_fp, drift = probe_fingerprint(
                base, graph.get("fingerprint") or {},
                max_files=(graph.get("stats") or {}).get("max_files"))
        except Exception:  # noqa: BLE001 — report what it can
            drift = None
        out = review_graph(graph, drift=drift)
        out["warning"] = warning
        return out

    return await _conditional(request, await run_in_threadpool(_review))


# ------------------------------------------------- architecture diagnosis
# Phase D P3-70 (#19): deterministic diagnosis (cycles / coupling /
# hotspots / layer breaks linked to source) + PR walkthrough marked on
# the architecture diagram. Computed from the existing code graph on
# request; nothing persisted.

@router.get("/code-graph/diagnosis")
async def graph_diagnosis(root: str | None = Query(default=None),
                          layers: str | None = Query(default=None),
                          top_n: int = Query(default=20, ge=1, le=200),
                          user=Depends(get_current_user),
                          request: Request = None):
    """Architecture diagnosis: dependency cycles, coupling, hotspots
    and layer breaks, each linked to ``file:line``, computed
    deterministically from the code graph (no model). ``layers`` is an
    optional comma-separated high->low layer list (path prefix or
    segment); the default is frontend > api_routes > backend. The
    response embeds a conclusion-first one-page explainer whose claims
    cite source lines."""
    graph, warning = await _graph_or_error(root, request=request)
    layer_list = [part.strip() for part in layers.split(",") if part.strip()] \
        if layers else None

    async def _produce():
        out = await run_in_threadpool(
            diagnose_architecture, graph, layers=layer_list, top_n=top_n)
        out["warning"] = warning
        return out

    return await _cached_conditional(
        request,
        _graph_cache_key("diagnosis", root, graph, warning,
                         tuple(layer_list or ()), top_n),
        _produce)


class WalkthroughIn(BaseModel):
    diff: str
    root: str | None = None


@router.post("/code-graph/walkthrough")
async def graph_walkthrough(payload: WalkthroughIn,
                            user=Depends(get_current_user),
                            request: Request = None):
    """PR walkthrough marked on the diagram: the diff's touched files
    as impact-ordered steps, each naming its architecture-diagram
    component, plus ``marks`` for the touched components. Read-only;
    the diff is never applied."""
    graph, warning = await _graph_or_error(payload.root, request=request)
    base = _resolve_root(payload.root)
    out = await run_in_threadpool(
        pr_walkthrough, graph, payload.diff, repo_root=base)
    out["warning"] = warning
    return out
