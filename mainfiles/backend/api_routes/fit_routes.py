"""
api_routes/fit_routes.py — model fit advisor API (Batch 7).

GET  /models/hardware           host CPU/RAM/GPU/VRAM detection (VRAM unknown
                                unless a GPU tool answers — never guessed)
GET  /models/catalogue          built-in catalogue (estimates, not live
                                measurements; embeddings marked non-runnable)
POST /models/recommend          ranked fit/speed/quality/context list
GET  /models/recommend          same ranked list, query params (scriptable
                                recommend-JSON for curl/agents; P3-19)
GET  /models/advisor/providers  configured providers' live models scored
                                against this machine (P3-19): local Ollama
                                models matched to the catalogue, cloud
                                models marked remote, Ollama reachability
POST /models/benchmark          timed generation via the provider stream
                                path; local (Ollama) only unless the caller
                                passes allow_remote=true — cloud models are
                                never benchmarked silently at the user's cost
GET  /models/benchmarks         stored benchmark results, newest first
POST /models/ollama/pull        start an Ollama pull (202 + poll id)
GET  /models/ollama/pulls/{id}   poll a pull
DELETE /models/ollama/{model}    delete an Ollama model

Benchmark 503: if no model is configured, the endpoint says so plainly
and returns no numbers — numbers are never faked.

P38-AUTO-AGENT: benchmark, batch-inference and subscription-CLI ask
were single-call spend paths with no idempotency key and no global
budget reservation. Benchmark/batch now reserve the worst case
before claiming the intent (``fit-benchmark`` / ``fit-batch``); a
replay returns the original result secret-scrubbed. Subscription
ask spends subscription quota, not the API budget, so it claims
without a reservation. The stored benchmark prompt is scrubbed.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

import httpx
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from .. import llm
from .. import local_engines as _le
from ..auth import get_current_user
from ..conditional_json import conditional_json
from ..config import clean_base_url, settings
from ..database import get_db
from ..http_client import async_client  # P9-PERF: shared SSL context
from ..model_fit import (
    CATALOGUE,
    ModelBenchmark,
    detect_hardware,
    recommend,
    run_benchmark,
    score_provider_models,
)
from ..run_history import scrub_replay_value
from ..single_call_once import KeyedIn, run_single_call_once
from backend.single_call_once import PreEffectRefusal, run_create_once
from .common import router

logger = logging.getLogger(__name__)

# RL-B: "start it with ollama serve" stranded a beginner who has
# never installed Ollama — the command just fails. Name the free
# install first, then the start command for people who have it.
OLLAMA_UNREACHABLE = (
    "Ollama is not reachable on this machine. If it is not installed "
    "yet, get it free from ollama.com/download and open it once. If "
    "it is installed, start it with `ollama serve`, then try again — "
    "or use a cloud key instead."
)

def _scrub_detail(text: str) -> str:
    """P40-AUTO-AGENT: engine/HF error text can echo a labelled
    secret (e.g. a create system prompt); scrub before it is
    returned or stored in a job record."""
    value = scrub_replay_value(str(text))
    return value if isinstance(value, str) else str(text)


_PULLS: dict[str, dict] = {}
_PULL_LOCK = threading.Lock()
_MAX_JOB_RECORDS = 512


def _prune_job_records(store: dict, active_status: str) -> None:
    """Bound a job-record store (P9-BACKEND): evict oldest finished
    records past the cap; never evict an active job. Caller holds
    the store's lock."""
    while len(store) > _MAX_JOB_RECORDS:
        victim = next((jid for jid, rec in store.items()
                       if rec.get("status") != active_status), None)
        if victim is None:
            break
        del store[victim]

# P3-19: hardware is detected once per 120 s, not once per click —
# spawning GPU tools on every recommend call is waste, and hardware
# does not change mid-session. model_fit.detect_hardware() stays pure;
# only the routes cache. Tests reset by clearing _HW_CACHE["value"].
_HW_CACHE: dict = {"at": 0.0, "value": None}
_HW_CACHE_TTL_S = 120.0


async def _cached_hardware() -> dict:
    now = time.monotonic()
    if _HW_CACHE["value"] is not None and now - _HW_CACHE["at"] < _HW_CACHE_TTL_S:
        return _HW_CACHE["value"]
    hw = await run_in_threadpool(detect_hardware)
    _HW_CACHE["at"] = now
    _HW_CACHE["value"] = hw
    return hw


async def _probe_ollama() -> dict:
    """Is the local Ollama server answering? Plain HTTP probe only —
    never starts Ollama, never guesses."""
    try:
        async with async_client(timeout=3) as client:
            resp = await client.get(f"{_ollama_base()}/api/tags")
            resp.raise_for_status()
            payload = resp.json()
            tags = payload.get("models") if isinstance(payload, dict) else None
            if not isinstance(tags, list):
                # Something answered 200, but not in Ollama's
                # shape — do not claim Ollama, do not len() a
                # string/dict into a fake model count.
                return {"reachable": False, "models": 0,
                        "error": "unexpected response from the "
                                 "configured Ollama address"}
            return {"reachable": True, "models": len(tags)}
    except Exception as exc:  # noqa: BLE001
        return {"reachable": False, "models": 0, "error": str(exc)[:200]}


def _ollama_base() -> str:
    return clean_base_url(settings.OLLAMA_BASE_URL)


@router.get("/models/hardware")
async def get_hardware(user=Depends(get_current_user)):
    return await _cached_hardware()


@router.get("/models/catalogue")
async def get_catalogue(user=Depends(get_current_user)):
    """Static model catalogue (estimates, not live measurements).

    REF-11 (D-REF-11-A4): this is the *catalogue* — built-in estimates
    from public model-card sizes, for fit advice and hardware
    planning. It is not the live list: for models your linked
    providers can actually serve right now, see GET /models.
    """
    return {"models": CATALOGUE,
            "note": ("Catalogue estimates from public model-card sizes, not live measurements. "
                     "For live models from your linked providers, see GET /models.")}


class RecommendIn(BaseModel):
    use_case: str | None = None
    max_context: int | None = None


async def _latest_benchmarks(db: AsyncSession,
                             user_id: str | None = None) -> dict[str, float]:
    """Latest measured tok/s per model id (provider-usage or
    estimated-words rows both count as stored measurements; the
    route labels them measured because a real run produced them,
    and model_fit marks the speed source accordingly)."""
    try:
        stmt = select(ModelBenchmark).order_by(
            ModelBenchmark.created_at.desc()).limit(200)
        if user_id is not None:
            stmt = stmt.where(ModelBenchmark.user_id == user_id)
        res = await db.execute(stmt)
        out: dict[str, float] = {}
        for row in res.scalars().all():
            if row.model_id not in out and row.tok_per_s:
                out[row.model_id] = row.tok_per_s
        return out
    except Exception as exc:
        # P4-B2 (P2-11): the caller falls back to estimates when this
        # is empty — log the failure so a benchmark-query outage is
        # observable instead of reading as "no benchmarks yet".
        logger.warning("Latest-benchmarks query failed: %s", exc)
        return {}


async def _recommend_payload(db: AsyncSession, use_case: str | None,
                             max_context: int | None,
                             user_id: str | None = None) -> dict:
    """Shared POST/GET recommend payload so the two shapes cannot drift."""
    hardware = await _cached_hardware()
    benchmarks = await _latest_benchmarks(db, user_id=user_id)
    return {
        "hardware": hardware,
        "recommendations": recommend(hardware, use_case, max_context,
                                     benchmarks=benchmarks),
        "measured_from_benchmarks": sorted(benchmarks),
    }


@router.post("/models/recommend")
async def recommend_models(payload: RecommendIn, db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    return await _recommend_payload(db, payload.use_case, payload.max_context,
                                    user_id=user.id)


@router.get("/models/recommend")
async def recommend_models_get(use_case: str | None = None,
                               max_context: int | None = None,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Scriptable recommend-JSON (P3-19): the same ranked payload as
    POST /models/recommend, via query params, for curl/agents."""
    return await _recommend_payload(db, use_case, max_context, user_id=user.id)


@router.get("/models/advisor/providers")
async def advisor_providers(db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Score the configured providers' live models against this machine
    (P3-19). Local Ollama models are matched to the catalogue and get
    the full four-dimension score; cloud models are marked remote
    (they consume no local memory) and are not given a weighted score.
    Advisory only — it never changes routing. Ollama reachability is
    probed so the UI can report a benchmark as unavailable honestly
    instead of attempting a doomed run."""
    hardware = await _cached_hardware()
    benchmarks = await _latest_benchmarks(db, user_id=user.id)
    try:
        live = await llm.list_models(db, user_id=user.id)
    except Exception:
        live = []
    models = [{
        "id": m.id,
        "name": m.name,
        "provider": m.provider,
        "provider_label": m.provider_label,
        "context_window": m.context_window,
        "input_price_per_token_usd": m.input_price_per_token_usd,
        "output_price_per_token_usd": m.output_price_per_token_usd,
    } for m in live]
    return {
        "hardware": hardware,
        "models": score_provider_models(hardware, models, benchmarks=benchmarks),
        "local_providers": {"ollama": await _probe_ollama()},
        "measured_from_benchmarks": sorted(benchmarks),
    }


class RouteIn(BaseModel):
    strategy: str = "priority"
    candidates: list[str] | None = None
    costs: dict[str, float] | None = None
    billable: list[str] | None = None
    # FIX23-SPEED: session ids key the pin registry; cap the key.
    session_id: str | None = Field(default=None, max_length=200)
    pin: bool = False


@router.post("/models/route")
async def route_model(payload: RouteIn, user=Depends(get_current_user)):
    """Smart gateway strategy choice over Sangam's provider registry:
    returns the chosen provider + why (scores/inputs shown), or
    available=false with a reason (fail-closed never bills).
    With pin=true and a session_id, the session is pinned to the
    chosen provider for subsequent chooses until unpinned — pass
    pin=false with the same session_id to keep the pin unchanged;
    unpinning is a client-side session reset (new session_id)."""
    from ..providers.fallback_chain import STRATEGIES, get_fallback_chain

    if payload.strategy not in STRATEGIES:
        raise HTTPException(422, f"Unknown strategy: {payload.strategy!r} "
                                 f"(known: {', '.join(STRATEGIES)})")
    chain = get_fallback_chain()
    if payload.pin and payload.session_id:
        # Pin only after choosing, so a pin never forces a dead provider.
        provider, reasons = chain.choose(payload.strategy, payload.candidates,
                                         costs=payload.costs,
                                         billable=set(payload.billable or []),
                                         session_id=None)
        if provider:
            chain.pin_session(payload.session_id, provider)
        return {"strategy": payload.strategy, "provider": provider,
                "reasons": reasons, "pinned_session": payload.session_id if provider else None}
    provider, reasons = chain.choose(payload.strategy, payload.candidates,
                                     costs=payload.costs,
                                     billable=set(payload.billable or []),
                                     session_id=payload.session_id)
    return {"strategy": payload.strategy, "provider": provider,
            "reasons": reasons,
            "pinned_provider": chain.pinned_provider(payload.session_id)}


class BenchmarkIn(KeyedIn):
    model_id: str | None = Field(default=None, max_length=300)
    prompt: str = Field(default="Say hello in one short sentence.",
                        max_length=8000)
    max_tokens: int | None = Field(default=64, ge=1, le=8192)
    allow_remote: StrictBool = False


@router.post("/models/benchmark")
async def benchmark_model(
    payload: BenchmarkIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    model_id = payload.model_id
    if not model_id:
        try:
            model_id = await llm.default_model_id(db, user_id=user.id)
        except Exception:
            model_id = None
    if not model_id:
        raise HTTPException(
            status_code=503,
            detail="No model is configured. Add a provider key or start Ollama, then try again.",
        )
    provider_id, separator, model_name = model_id.partition("::")
    if not separator and model_id.startswith("ollama:"):
        provider_id, model_name = "ollama", model_id.removeprefix("ollama:")
    is_local = provider_id == "ollama" and bool(model_name.strip())
    if not is_local and not payload.allow_remote:
        raise HTTPException(
            status_code=422,
            detail="Benchmarking is for local models unless allow_remote=true is passed explicitly.",
        )
    if is_local:
        # RL-B: Serve & test on a machine without Ollama (or without
        # the model downloaded) used to surface as the generic
        # "Sangam is not ready for that yet. Try again in a moment."
        # — retrying could never fix it. Say the real fix plainly,
        # before any spend reservation is claimed.
        try:
            resp = await run_in_threadpool(
                httpx.get, f"{_ollama_base()}/api/tags", timeout=5)
            resp.raise_for_status()
            tags = resp.json().get("models") or []
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=503, detail=OLLAMA_UNREACHABLE) from exc
        downloaded = {
            str(tag.get("name") or tag.get("model") or "")
            for tag in tags if isinstance(tag, dict)}
        wanted = model_name.strip()
        if wanted not in downloaded and f"{wanted}:latest" not in downloaded:
            raise HTTPException(
                status_code=503,
                detail="That model is not downloaded in Ollama yet. "
                       "Download it first, then choose Serve and test.")
    stream_model_id = f"ollama::{model_name}" if is_local else model_id
    messages = [{"role": "user", "content": payload.prompt}]

    async def _produce():
        try:
            result = await run_benchmark(
                llm.stream_completion(stream_model_id, messages, db, max_tokens=payload.max_tokens, user_id=user.id, routing_rules=False)
            )
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            from ..contracts import redact_error_message  # noqa: PLC0415

            raise HTTPException(
                status_code=503,
                detail="Benchmark failed: "
                       + redact_error_message(str(exc))) from exc
        row = ModelBenchmark(
            id=uuid.uuid4().hex[:12],
            user_id=user.id,
            model_id=model_id,
            # P38: the prompt is the user's words; a labelled secret
            # in it must not persist or ride back out on the list.
            prompt=scrub_replay_value(payload.prompt),
            ttft_s=result["ttft_s"],
            tokens=result["tokens"],
            duration_s=result["duration_s"],
            tok_per_s=result["tok_per_s"],
            token_source=result["token_source"],
        )
        db.add(row)
        await db.commit()
        return {"model_id": model_id, **result}

    return await run_single_call_once(
        user.id, scope="fit-benchmark", label="benchmark", kind="fit",
        key=payload.idempotency_key, text=payload.prompt,
        model_id=stream_model_id, calls=1,
        output_tokens=payload.max_tokens or 64, produce=_produce)


@router.get("/models/benchmarks")
async def list_benchmarks(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    # FIX7-SEC: own runs only (legacy NULL-owner rows stay hidden).
    # FIX41-C: light list — no screen reads the prompt from
    # the list (the benchmark screen shows model/timing),
    # but every row hauled/shipped it whole (8,000 chars;
    # 50 rows = 410 KB). Omitted, not emptied.
    res = await db.execute(
        select(ModelBenchmark.id, ModelBenchmark.model_id,
               ModelBenchmark.ttft_s, ModelBenchmark.tokens,
               ModelBenchmark.duration_s, ModelBenchmark.tok_per_s,
               ModelBenchmark.token_source, ModelBenchmark.created_at)
        .where(ModelBenchmark.user_id == user.id)
        .order_by(ModelBenchmark.created_at.desc()).limit(50)
    )
    rows = res.all()
    return {"benchmarks": [
        {
            "id": r.id, "model_id": r.model_id,
            "ttft_s": r.ttft_s, "tokens": r.tokens, "duration_s": r.duration_s,
            "tok_per_s": r.tok_per_s, "token_source": r.token_source,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]}


# ---------------------------------------------------------------- Ollama mgmt

class OllamaPullIn(BaseModel):
    model: str = Field(max_length=200)


def _pull_key(model: str) -> str:
    # Ollama uses the latest tag when a tag is omitted.
    return model if ":" in model.rsplit("/", 1)[-1] else f"{model}:latest"


def _update_pull(pull_id: str, status: str, detail: str) -> None:
    with _PULL_LOCK:
        # P40-AUTO-AGENT: a terminal pull record is never overwritten
        # by a late worker update; detail is secret-scrubbed.
        rec = _PULLS.get(pull_id)
        if rec is None or rec.get("status") in ("success", "error"):
            return
        rec.update(status=status, detail=_scrub_detail(detail)[:500])


def _pull_worker(pull_id: str, model: str) -> None:
    try:
        completed = False
        with httpx.stream(
            "POST", f"{_ollama_base()}/api/pull", json={"model": model, "name": model, "stream": True},
            timeout=3600,
        ) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(data, dict):
                    continue
                if data.get("error"):
                    _update_pull(pull_id, "error", str(data["error"]))
                    return
                status = data.get("status")
                if status == "success":
                    completed = True
                elif isinstance(status, str) and status:
                    _update_pull(pull_id, "pulling", status)
        if completed:
            _update_pull(pull_id, "success", "")
        else:
            _update_pull(pull_id, "error", "Ollama ended the download before confirming success.")
    except Exception as exc:  # noqa: BLE001
        _update_pull(pull_id, "error", str(exc))


@router.post("/models/ollama/pull", status_code=202)
async def ollama_pull(payload: OllamaPullIn, user=Depends(get_current_user)):
    model = payload.model.strip()
    if not model:
        raise HTTPException(status_code=422, detail="Enter a model name.")
    try:
        resp = await run_in_threadpool(httpx.get, f"{_ollama_base()}/api/tags", timeout=5)
        resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=OLLAMA_UNREACHABLE) from exc
    with _PULL_LOCK:
        # SG-0010 (D-UIP2-1): the active-pull dedup matches only the
        # caller's own pulls — another account's active pull for the
        # same model must not hand out its poll id. The pull itself is
        # server-global in Ollama; only the poll handle is per-account.
        active = next((pull for pull in _PULLS.values()
                       if pull.get("user_id") == user.id
                       and pull["status"] == "pulling" and _pull_key(pull["model"]) == _pull_key(model)), None)
        if active:
            return {k: v for k, v in active.items() if k != "user_id"}
        pull_id = uuid.uuid4().hex[:12]
        _PULLS[pull_id] = {"id": pull_id, "model": model, "status": "pulling", "detail": "",
                          "user_id": user.id}
        _prune_job_records(_PULLS, "pulling")
    thread = threading.Thread(target=_pull_worker, args=(pull_id, model), daemon=True)
    try:
        thread.start()
    except RuntimeError as exc:
        _update_pull(pull_id, "error", "Could not start the download worker.")
        raise HTTPException(status_code=503, detail="Could not start the download worker.") from exc
    return {"id": pull_id, "model": model, "status": "pulling"}


@router.get("/models/ollama/pulls/{pull_id}")
async def ollama_pull_status(pull_id: str, request: Request = None,
                             user=Depends(get_current_user)):
    with _PULL_LOCK:
        rec = _PULLS.get(pull_id)
        # SG-0010 (D-UIP2-1): a pull id is a per-account poll handle —
        # another account gets the same 404 as an unknown id.
        if not rec or rec.get("user_id") != user.id:
            raise HTTPException(status_code=404, detail="Unknown pull id")
        payload = {k: v for k, v in rec.items() if k != "user_id"}
    # FIX50-D: 3 s poll; unchanged status/detail is 304/0 B.
    return conditional_json(request, payload)


@router.delete("/models/ollama/{model:path}")
async def ollama_delete(model: str, user=Depends(get_current_user)):
    try:
        resp = await run_in_threadpool(httpx.request, "DELETE", f"{_ollama_base()}/api/delete",
                                       json={"model": model, "name": model}, timeout=30)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=OLLAMA_UNREACHABLE) from exc
    if resp.status_code == 404:
        raise HTTPException(status_code=404, detail=f"Ollama model not found: {model}")
    if resp.status_code >= 400:
        raise HTTPException(status_code=502, detail=_scrub_detail(
            f"Ollama delete failed: {resp.text[:200]}"))
    return {"model": model, "deleted": True}


# P8-EXT-1 (Open WebUI row #16): copy + create-from-existing complete
# Ollama model management (pull/delete already existed). Create is
# declarative: base model + optional system prompt + allowlisted
# sampling parameters — no arbitrary Modelfile text reaches Ollama.
_OLLAMA_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/:]{0,199}$")
_OLLAMA_PARAM_RANGES = {
    "temperature": (0.0, 2.0), "top_p": (0.0, 1.0),
    "repeat_penalty": (0.0, 2.0),
}
_OLLAMA_PARAM_INTS = {"top_k": (0, 1000), "num_ctx": (128, 1_048_576),
                      "seed": (0, 2_147_483_647)}


def _ollama_name(raw: str, field: str) -> str:
    name = (raw or "").strip()
    if not _OLLAMA_NAME_RE.match(name):
        raise HTTPException(
            status_code=422,
            detail=f"{field} must be a model name like 'llama3.1' or "
                   "'my-model:v1' (letters, digits, '.', '_', '-', '/').")
    return name


class OllamaCopyIn(KeyedIn):
    source: str = Field(max_length=200)
    destination: str = Field(max_length=200)


@router.post("/models/ollama/copy")
async def ollama_copy(payload: OllamaCopyIn, user=Depends(get_current_user)):
    source = _ollama_name(payload.source, "Source")
    destination = _ollama_name(payload.destination, "New name")
    if _pull_key(source) == _pull_key(destination):
        raise HTTPException(status_code=422,
                            detail="The new name is the same as the source.")

    async def _produce():
        # P40-AUTO-AGENT: one copy per intent — a retry used to
        # overwrite the destination model again. Unreachable/404
        # are pre-effect (nothing copied): intent not burned.
        try:
            resp = await run_in_threadpool(
                httpx.post, f"{_ollama_base()}/api/copy",
                json={"source": source, "destination": destination},
                timeout=60)
        except Exception as exc:  # noqa: BLE001
            raise PreEffectRefusal(503, OLLAMA_UNREACHABLE) from exc
        if resp.status_code == 404:
            raise PreEffectRefusal(
                404, f"Ollama model not found: {source}")
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail=_scrub_detail(
                f"Ollama copy failed: {resp.text[:200]}"))
        return {"source": source, "model": destination, "copied": True}

    return await run_create_once(
        user.id, scope="fit-ollama-copy", label="model copy",
        kind="fit", key=payload.idempotency_key, produce=_produce,
        status_code=200)


class OllamaCreateIn(KeyedIn):
    model: str = Field(max_length=200)
    from_model: str = Field(max_length=200)
    system: str = Field(default="", max_length=20_000)
    parameters: dict = Field(default_factory=dict)
    # P8-MISC-1 Modelfile surface, structured: template/license are
    # JSON fields to Ollama's create API, never raw Modelfile text.
    template: str = Field(default="", max_length=20_000)
    license: str = Field(default="", max_length=20_000)


@router.post("/models/ollama/create")
async def ollama_create(payload: OllamaCreateIn,
                        user=Depends(get_current_user)):
    model = _ollama_name(payload.model, "New model name")
    from_model = _ollama_name(payload.from_model, "Base model")
    parameters: dict = {}
    for key, value in (payload.parameters or {}).items():
        if key in _OLLAMA_PARAM_RANGES:
            low, high = _OLLAMA_PARAM_RANGES[key]
            if not isinstance(value, (int, float)) or isinstance(value, bool) \
                    or not low <= value <= high:
                raise HTTPException(status_code=422,
                                    detail=f"{key} must be between {low} and {high}.")
            parameters[key] = float(value)
        elif key in _OLLAMA_PARAM_INTS:
            low, high = _OLLAMA_PARAM_INTS[key]
            if not isinstance(value, int) or isinstance(value, bool) \
                    or not low <= value <= high:
                raise HTTPException(status_code=422,
                                    detail=f"{key} must be a whole number "
                                           f"between {low} and {high}.")
            parameters[key] = value
        elif key == "stop":
            if not isinstance(value, list) or len(value) > 4 or not all(
                    isinstance(s, str) and 0 < len(s) <= 100 for s in value):
                raise HTTPException(status_code=422,
                                    detail="stop must be up to 4 short strings.")
            parameters[key] = value
        else:
            raise HTTPException(
                status_code=422,
                detail=f"Parameter {key!r} is not supported here. Supported: "
                       + ", ".join(sorted([*_OLLAMA_PARAM_RANGES,
                                           *_OLLAMA_PARAM_INTS, "stop"])) + ".")
    body: dict = {"model": model, "from": from_model, "stream": False}
    if payload.system.strip():
        body["system"] = payload.system
    if payload.template.strip():
        body["template"] = payload.template
    if payload.license.strip():
        body["license"] = payload.license
    if parameters:
        body["parameters"] = parameters
    async def _produce():
        # P40-AUTO-AGENT: one create per intent (a retry overwrote
        # the custom model again); unreachable/404 burn no intent.
        try:
            resp = await run_in_threadpool(
                httpx.post, f"{_ollama_base()}/api/create", json=body,
                timeout=300)
        except Exception as exc:  # noqa: BLE001
            raise PreEffectRefusal(503, OLLAMA_UNREACHABLE) from exc
        if resp.status_code == 404:
            raise PreEffectRefusal(
                404, f"Base model not found in Ollama: {from_model}")
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail=_scrub_detail(
                f"Ollama create failed: {resp.text[:200]}"))
        return {"model": model, "from_model": from_model,
                "created": True}

    return await run_create_once(
        user.id, scope="fit-ollama-create", label="model create",
        kind="fit", key=payload.idempotency_key, produce=_produce,
        status_code=200)


# ------------------------------------------- P7-16 local engines (expanded)
# Detection grew from 3 locals (Ollama/LM Studio/vLLM, P3-76) to 10:
# + llama.cpp server, Jan, GPT4All, KoboldCpp, text-generation-webui,
# LocalAI, MLX (Apple Silicon / explicitly configured). Shared-port
# engines are fingerprint-verified; models carry hardware-fit marks
# (incl. the "runs partly on CPU" offload notice) and the same model
# across engines is linked. Serve & test works for every
# OpenAI-compatible local. Honest unavailable (503) when a server
# does not answer — never a fake "served" state. Sangam bundles and
# installs no engine; the only process it starts is a user-present
# llama.cpp binary, via the lifecycle routes below.


LOCAL_SERVE_ENGINES = {
    spec["id"]: (spec["label"], spec["setting"], spec["hint"])
    for spec in _le.ENGINE_SPECS if spec["kind"] == "openai"
}


class LocalServeIn(BaseModel):
    model: str = Field(default="", max_length=200)


@router.get("/models/local-engines")
async def local_engines(user=Depends(get_current_user)):
    """Detect local inference engines: reachability, their models
    with hardware-fit marks, and cross-engine model linking."""
    hardware = await _cached_hardware()
    result = await _le.detect_local_engines(hardware)
    return {"hardware": hardware, **result}


@router.post("/models/{engine}/serve")
async def local_serve(engine: str, payload: LocalServeIn,
                      user=Depends(get_current_user)):
    """Serve & test via any OpenAI-compatible local engine: prove the
    named (or first loaded) model answers a tiny completion.
    503 when unavailable."""
    spec = LOCAL_SERVE_ENGINES.get(engine)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown local engine: {engine}")
    label, setting, hint = spec
    base = _le.engine_base(_le.SPECS_BY_ID[engine])
    if base is None:
        raise HTTPException(
            status_code=503,
            detail=f"{label} is not applicable on this machine. {hint}")
    started = time.monotonic()
    try:
        async with async_client(timeout=30, trust_env=False) as client:
            resp = await client.get(f"{base}/models")
            resp.raise_for_status()
            models = [m.get("id") for m in resp.json().get("data") or []
                      if isinstance(m, dict) and m.get("id")]
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=503,
            detail=f"{label} is not reachable on this computer. {hint}") from exc
    model = payload.model.strip() or (models[0] if models else "")
    if not model:
        raise HTTPException(
            status_code=503,
            detail=f"{label} is reachable but no model is loaded. {hint}")
    if models and model not in models:
        raise HTTPException(
            status_code=422,
            detail=f"{label} is not serving {model!r} "
                   f"(loaded: {', '.join(models[:5])}).")
    try:
        async with async_client(timeout=30, trust_env=False) as client:
            chat = await client.post(f"{base}/chat/completions", json={
                "model": model,
                "messages": [{"role": "user", "content": "Say hello in one short sentence."}],
                "max_tokens": 32,
            })
            chat.raise_for_status()
            data = chat.json()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=503,
            detail=f"{label} is not reachable on this computer. {hint}") from exc
    reply = ""
    try:
        reply = data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        reply = ""
    if not reply.strip():
        raise HTTPException(
            status_code=503,
            detail=f"{label} answered but returned no reply for {model}.")
    return {"engine": engine, "label": label, "model": model, "served": True,
            "reply": reply.strip()[:300],
            "elapsed_s": round(time.monotonic() - started, 2)}


# --------------------------------- P7-16 HF fit-checked quant download
# Inspect first (files + sizes + fit marks + recommended quant),
# download only on an explicitly confirmed request. A too-big quant
# is refused unless force=true; a CPU-offload quant requires
# acknowledge_offload=true; free disk is checked before starting.
# Downloads resume from .part (Range) and are verified (size,
# SHA-256 when published, GGUF magic) before promotion. No silent
# downloads anywhere in this flow.

class HfInspectIn(BaseModel):
    repo: str = Field(max_length=300)


class HfDownloadIn(BaseModel):
    repo: str = Field(max_length=300)
    filename: str = Field(default="", max_length=300)
    confirm_download: StrictBool = False
    acknowledge_offload: StrictBool = False
    force: StrictBool = False


_HF_DOWNLOADS: dict[str, dict] = {}
_HF_LOCK = threading.Lock()


@router.post("/models/hf/inspect")
async def hf_inspect(payload: HfInspectIn, user=Depends(get_current_user)):
    hardware = await _cached_hardware()
    try:
        return await _le.inspect_hf_repo(payload.repo, hardware)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502,
                            detail=_scrub_detail(
                f"Hugging Face lookup failed: {str(exc)[:200]}")) from exc


def _hf_terminal(job_id: str, status: str, detail: str,
                 extra: dict | None = None) -> bool:
    """P40-AUTO-AGENT: conditional terminal transition — only a
    still-downloading record settles; a late worker can never
    overwrite a finished/cancelled record. Detail is scrubbed."""
    with _HF_LOCK:
        rec = _HF_DOWNLOADS.get(job_id)
        if rec is None or rec.get("status") != "downloading":
            return False
        rec.update(status=status, detail=_scrub_detail(detail)[:500],
                   **(extra or {}))
        return True


def _hf_worker(job_id: str, repo: str, filename: str,
               expected_size, expected_sha256) -> None:
    def progress(done, total):
        with _HF_LOCK:
            rec = _HF_DOWNLOADS.get(job_id)
            if rec is not None and rec.get("status") == "downloading":
                rec.update(bytes_done=done, bytes_total=total)

    def cancelled():
        with _HF_LOCK:
            rec = _HF_DOWNLOADS.get(job_id)
            return bool(rec and rec.get("cancel_requested"))

    try:
        result = _le.download_hf_file(
            repo, filename, _le.local_models_dir(),
            expected_size=expected_size, expected_sha256=expected_sha256,
            progress=progress, cancelled=cancelled)
        _hf_terminal(job_id, "success", "", result)
    except _le.DownloadCancelled as exc:
        _hf_terminal(job_id, "cancelled", str(exc))
    except Exception as exc:  # noqa: BLE001
        _hf_terminal(job_id, "error", str(exc))


@router.post("/models/hf/download", status_code=202)
async def hf_download(payload: HfDownloadIn, user=Depends(get_current_user)):
    if not payload.confirm_download:
        raise HTTPException(
            status_code=422,
            detail="Downloads are never silent: inspect the repo, check the "
                   "quant's size and fit mark, then resend with confirm_download=true.")
    hardware = await _cached_hardware()
    try:
        inspected = await _le.inspect_hf_repo(payload.repo, hardware)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502,
                            detail=_scrub_detail(
                f"Hugging Face lookup failed: {str(exc)[:200]}")) from exc
    filename = payload.filename.strip() or inspected["recommended_filename"] or ""
    if not filename:
        raise HTTPException(
            status_code=422,
            detail="No quant in this repo fits this machine, so none was "
                   "recommended. Pick a file explicitly with force=true to override.")
    chosen = next((f for f in inspected["files"] if f["filename"] == filename), None)
    if chosen is None:
        raise HTTPException(status_code=422,
                            detail=f"{filename!r} is not a .gguf file in {inspected['repo']}.")
    mark = chosen["fit"]["mark"]
    if mark == "too_big" and not payload.force:
        raise HTTPException(
            status_code=422,
            detail=f"Fit check refused this quant: {chosen['fit']['notice']} "
                   "Resend with force=true only if you really want it.")
    if mark in ("cpu_offload", "fits_ram_cpu") and not payload.acknowledge_offload:
        raise HTTPException(
            status_code=422,
            detail=f"Fit check: {chosen['fit']['notice']} "
                   "Resend with acknowledge_offload=true to accept that.")
    size = chosen["size_bytes"]
    dest = _le.local_models_dir()
    if size:
        free = shutil.disk_usage(dest).free
        already = dest / Path(filename).name
        have = already.stat().st_size if already.exists() else 0
        part = already.with_suffix(already.suffix + ".part")
        have = max(have, part.stat().st_size if part.exists() else 0)
        if free < max(0, size - have):
            raise HTTPException(
                status_code=507,
                detail=f"Not enough free disk: need {size - have} more bytes, "
                       f"{free} available in {dest}.")
    with _HF_LOCK:
        active = next((j for j in _HF_DOWNLOADS.values()
                       if j.get("user_id") == user.id and j["status"] == "downloading"
                       and j["repo"] == inspected["repo"]
                       and j["filename"] == filename), None)
        if active:
            return {k: v for k, v in active.items()
                    if k not in ("user_id", "cancel_requested")}
        job_id = uuid.uuid4().hex[:12]
        _HF_DOWNLOADS[job_id] = {
            "id": job_id, "repo": inspected["repo"], "filename": filename,
            "status": "downloading", "detail": "", "bytes_done": 0,
            "bytes_total": size, "fit": chosen["fit"],
            "user_id": user.id, "cancel_requested": False}
        _prune_job_records(_HF_DOWNLOADS, "downloading")
    thread = threading.Thread(
        target=_hf_worker,
        args=(job_id, inspected["repo"], filename, size, chosen["sha256"]),
        daemon=True)
    try:
        thread.start()
    except RuntimeError as exc:
        with _HF_LOCK:
            _HF_DOWNLOADS[job_id].update(status="error",
                                         detail="Could not start the download worker.")
        raise HTTPException(status_code=503,
                            detail="Could not start the download worker.") from exc
    with _HF_LOCK:
        return {k: v for k, v in _HF_DOWNLOADS[job_id].items()
                if k not in ("user_id", "cancel_requested")}


@router.get("/models/hf/downloads/{job_id}")
async def hf_download_status(job_id: str, user=Depends(get_current_user)):
    with _HF_LOCK:
        rec = _HF_DOWNLOADS.get(job_id)
        if not rec or rec.get("user_id") != user.id:
            raise HTTPException(status_code=404, detail="Unknown download id")
        return {k: v for k, v in rec.items()
                if k not in ("user_id", "cancel_requested")}


@router.post("/models/hf/downloads/{job_id}/cancel")
async def hf_download_cancel(job_id: str, user=Depends(get_current_user)):
    with _HF_LOCK:
        rec = _HF_DOWNLOADS.get(job_id)
        if not rec or rec.get("user_id") != user.id:
            raise HTTPException(status_code=404, detail="Unknown download id")
        # P40-AUTO-AGENT: cancelling a finished download is a
        # truthful no-op — it must not claim a cancel was requested
        # on a success/error record.
        if rec["status"] != "downloading":
            return {"id": job_id, "status": rec["status"],
                    "cancel_requested": bool(rec.get("cancel_requested")),
                    "note": "This download already finished, so there "
                            "was nothing to cancel."}
        rec["cancel_requested"] = True
        return {"id": job_id, "status": rec["status"], "cancel_requested": True,
                "note": "The partial file is kept so the download can resume."}


@router.get("/models/local-files")
async def local_files(user=Depends(get_current_user)):
    """GGUF files Sangam downloaded (LOCAL_MODELS_DIR), with fit marks."""
    hardware = await _cached_hardware()
    return {"directory": str(_le.local_models_dir()),
            "files": _le.list_local_files(hardware)}


# ------------------------------------ P7-16 llama.cpp serve lifecycle
# Only a binary already on the machine is driven (LLAMA_CPP_BINARY or
# llama-server on PATH); absent = honest 503, never a download. The
# server binds 127.0.0.1; stop only terminates Sangam's own child.

class LlamaStartIn(BaseModel):
    model_path: str = Field(default="", max_length=1000)
    filename: str = Field(default="", max_length=300)
    port: int = 8080
    context: int | None = None
    gpu_layers: int | None = None
    wait_seconds: float = 10.0


@router.get("/models/llama-cpp/status")
async def llama_cpp_status(user=Depends(get_current_user)):
    status = _le.LLAMA_SERVER.status()
    if status["running"]:
        healthy = await _le.LLAMA_SERVER.wait_healthy(timeout_s=0)
        status["health"] = healthy.get("health")
    return status


@router.post("/models/llama-cpp/start")
async def llama_cpp_start(payload: LlamaStartIn, user=Depends(get_current_user)):
    model_path = payload.model_path.strip()
    if not model_path and payload.filename.strip():
        name = Path(payload.filename.strip()).name
        model_path = str(_le.local_models_dir() / name)
    if not model_path:
        raise HTTPException(status_code=422,
                            detail="Give model_path or a downloaded filename.")
    try:
        _le.LLAMA_SERVER.start(model_path, port=payload.port,
                               context=payload.context,
                               gpu_layers=payload.gpu_layers)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    status = await _le.LLAMA_SERVER.wait_healthy(timeout_s=payload.wait_seconds)
    if status.get("health") == "exited":
        raise HTTPException(
            status_code=503,
            detail="llama.cpp server exited during startup. "
                   f"Last logs: {' | '.join(_le.LLAMA_SERVER.logs(5))}")
    return status


@router.post("/models/llama-cpp/stop")
async def llama_cpp_stop(user=Depends(get_current_user)):
    return _le.LLAMA_SERVER.stop()


@router.get("/models/llama-cpp/logs")
async def llama_cpp_logs(lines: int = 100, user=Depends(get_current_user)):
    return {"logs": _le.LLAMA_SERVER.logs(lines)}


# ------------------------------------------------- P8-MISC-1 fit depth
class WhatIfIn(BaseModel):
    ram_gb: float | None = Field(default=None, gt=0, le=4096)
    vram_gb: float | None = Field(default=None, gt=0, le=1024)
    gpus: list[dict] = Field(default_factory=list, max_length=16)
    unified: bool = False
    use_case: str | None = None
    max_context: int | None = Field(default=None, ge=512, le=1_048_576)


@router.post("/models/what-if")
async def models_what_if(payload: WhatIfIn, user=Depends(get_current_user)):
    """Hardware simulation: plan before buying. Same recommend()
    maths on simulated hardware, labelled simulated throughout —
    never mixed with this machine's detected hardware."""
    from ..model_fit import simulated_hardware
    hardware = simulated_hardware(ram_gb=payload.ram_gb,
                                  vram_gb=payload.vram_gb,
                                  gpus=payload.gpus,
                                  unified=payload.unified)
    rows = recommend(hardware, use_case=payload.use_case,
                     max_context=payload.max_context)
    return {"simulated": True, "hardware": hardware,
            "recommendations": rows,
            "note": ("Simulated hardware — estimates for planning a "
                     "purchase, not measurements of this machine.")}


class ClusterFitIn(BaseModel):
    model_id: str = Field(max_length=100)
    quant: str = Field(default="Q4_K", max_length=32)
    machines: list[dict] = Field(max_length=32)
    context: int = Field(default=8192, ge=512, le=1_048_576)


@router.post("/models/cluster-fit")
async def models_cluster_fit(payload: ClusterFitIn,
                             user=Depends(get_current_user)):
    """Cluster fit across machines (estimate only; no Ray/vLLM
    control). Unknown catalogue model/quant is a plain 422."""
    from ..model_fit import BYTES_PER_PARAM, cluster_fit
    entry = next((e for e in CATALOGUE if e["id"] == payload.model_id), None)
    if entry is None:
        raise HTTPException(status_code=422, detail=(
            f"Unknown catalogue model {payload.model_id!r}. "
            f"Use one of: {', '.join(e['id'] for e in CATALOGUE)}"))
    if payload.quant not in BYTES_PER_PARAM:
        raise HTTPException(status_code=422, detail=(
            f"Unknown quant {payload.quant!r}. "
            f"Use one of: {', '.join(sorted(BYTES_PER_PARAM))}"))
    return cluster_fit(entry, payload.quant, payload.machines,
                       context=payload.context)


@router.get("/models/storage-plan")
async def models_storage_plan(user=Depends(get_current_user)):
    """Storage planner: per-engine known bytes, local GGUF files,
    linked-duplicate waste, free disk. Read-only."""
    hardware = await _cached_hardware()
    detected = await _le.detect_local_engines(hardware)
    plan = _le.storage_plan(detected["engines"],
                            _le.list_local_files(hardware))
    return {"hardware": hardware, **plan}


class BatchInferenceIn(KeyedIn):
    model_id: str | None = Field(default=None, max_length=300)
    prompts: list[str] = Field(min_length=1, max_length=50)
    system: str = Field(default="", max_length=8000)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=256, ge=1, le=8192)
    seed: int | None = None
    allow_remote: StrictBool = False


@router.post("/models/batch-inference")
async def models_batch_inference(payload: BatchInferenceIn,  # noqa: PLR0915
                                 db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    """Batch dataset inference: run one model over up to 50 prompts,
    per-row ok/error, JSONL-shaped results. Local (Ollama) by
    default; remote needs allow_remote=true (benchmark precedent —
    never spend silently). Deterministic default: temperature 0,
    seed forwarded in sampling when given."""
    model_id = payload.model_id
    if not model_id:
        try:
            model_id = await llm.default_model_id(db, user_id=user.id)
        except Exception:
            model_id = None
    if not model_id:
        raise HTTPException(status_code=503, detail=(
            "No model is configured. Add a provider key or start "
            "Ollama, then try again."))
    provider_id, separator, model_name = model_id.partition("::")
    if not separator and model_id.startswith("ollama:"):
        provider_id, model_name = "ollama", model_id.removeprefix("ollama:")
    is_local = provider_id == "ollama" and bool(model_name.strip())
    if not is_local and not payload.allow_remote:
        raise HTTPException(status_code=422, detail=(
            "Batch inference is for local models unless "
            "allow_remote=true is passed explicitly."))
    stream_model_id = f"ollama::{model_name}" if is_local else model_id
    sampling = {"seed": payload.seed} if payload.seed is not None else None
    valid = [p for p in payload.prompts
             if isinstance(p, str) and p.strip() and len(p) <= 32000]

    async def _produce():
        return await _batch_results(
            payload, db, user, model_id, stream_model_id, sampling)

    return await run_single_call_once(
        user.id, scope="fit-batch", label="batch inference", kind="fit",
        key=payload.idempotency_key,
        text=payload.system + max(valid, key=len, default=""),
        model_id=stream_model_id, calls=max(1, len(valid)),
        output_tokens=payload.max_tokens, produce=_produce,
        summary=lambda out: {"model_id": out.get("model_id"),
                             "rows": out.get("rows"),
                             "succeeded": out.get("succeeded")})


async def _batch_results(  # noqa: PLR0913, PLR0917 — route context, all named
        payload, db, user, model_id, stream_model_id, sampling):
    results = []
    for index, prompt in enumerate(payload.prompts):
        if not isinstance(prompt, str) or not prompt.strip() \
                or len(prompt) > 32000:
            results.append({"index": index, "ok": False,
                            "error": "Prompt must be 1-32000 characters."})
            continue
        messages = ([{"role": "system", "content": payload.system}]
                    if payload.system.strip() else []) + [
            {"role": "user", "content": prompt}]
        started = time.monotonic()
        try:
            parts = []
            async for chunk in llm.stream_completion(
                    stream_model_id, messages, db,
                    temperature=payload.temperature,
                    max_tokens=payload.max_tokens, user_id=user.id,
                    routing_rules=False, sampling=sampling):
                text = chunk if isinstance(chunk, str) else str(
                    getattr(chunk, "text", "") or "")
                parts.append(text)
            # P38: scrub each output before the JSONL is built, so
            # the stored/replayed batch cannot persist a labelled
            # secret the model echoed.
            results.append({
                "index": index, "ok": True,
                "output": scrub_replay_value("".join(parts)),
                "elapsed_s": round(time.monotonic() - started, 3)})
        except Exception as exc:  # noqa: BLE001 — per-row error, batch continues
            from ..contracts import redact_error_message  # noqa: PLC0415

            results.append({"index": index, "ok": False,
                            "error": redact_error_message(
                                str(exc))[:300],
                            "elapsed_s": round(time.monotonic() - started, 3)})
    return {
        "model_id": model_id, "rows": len(results),
        "succeeded": sum(1 for r in results if r["ok"]),
        "results": results,
        "jsonl": "\n".join(json.dumps(r) for r in results),
        "note": ("Temperature 0 + seed is deterministic only where the "
                 "provider honours seed; Sangam forwards it and says so."),
    }


@router.get("/models/ollama/{model:path}/modelfile")
async def ollama_modelfile(model: str, user=Depends(get_current_user)):
    """Ollama Modelfile surface (read): /api/show's modelfile,
    template, parameters and license for one installed model."""
    model = _ollama_name(model, "Model")
    try:
        resp = await run_in_threadpool(
            httpx.post, f"{_ollama_base()}/api/show",
            json={"model": model, "name": model}, timeout=30)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=OLLAMA_UNREACHABLE) from exc
    if resp.status_code == 404:
        raise HTTPException(status_code=404,
                            detail=f"Ollama model not found: {model}")
    if resp.status_code >= 400:
        raise HTTPException(status_code=502, detail=(
            f"Ollama show failed: {resp.text[:200]}"))
    data = resp.json() if resp.headers.get("content-type", "").startswith(
        "application/json") else {}
    return {
        "model": model,
        "modelfile": data.get("modelfile") or "",
        "template": data.get("template") or "",
        "parameters": data.get("parameters") or "",
        "license": data.get("license") or "",
        "details": data.get("details") or {},
        "note": ("Edit via create with structured system/template/"
                 "parameters/license fields — raw Modelfile text is "
                 "never sent to Ollama."),
    }


# ------------------------------------------- P8-MISC-1 subscription CLIs
@router.get("/system/subscription-clis")
async def subscription_clis(user=Depends(get_current_user)):
    """Detect signed-in subscription CLIs (claude/codex/gemini).
    Presence only — Sangam stores no subscription credentials."""
    from ..subscription_clis import detect_subscription_clis
    return {"clis": detect_subscription_clis(),
            "note": ("One-shot asks spend your subscription quota and "
                     "need you to tick confirm first. "
                     "No API key is used.")}


class SubscriptionAskIn(KeyedIn):
    prompt: str = Field(min_length=1, max_length=32000)
    confirm: StrictBool = False
    timeout_s: int = Field(default=300, ge=5, le=900)


@router.post("/system/subscription-clis/{cli_id}/ask")
async def subscription_cli_ask(cli_id: str, payload: SubscriptionAskIn,
                               user=Depends(get_current_user)):
    if not payload.confirm:
        raise HTTPException(status_code=422, detail=(
            "Tick confirm first — this spends your subscription "
            "quota through the CLI you signed into."))
    from ..subscription_clis import (SubscriptionCliError,
                                     ask_subscription_cli)
    from ..tools.builtin import _get_workspace_root

    async def _produce():
        try:
            return await run_in_threadpool(
                ask_subscription_cli, cli_id, payload.prompt,
                _get_workspace_root(), payload.timeout_s)
        except SubscriptionCliError as exc:
            from ..contracts import redact_error_message  # noqa: PLC0415

            raise HTTPException(
                status_code=503,
                detail=redact_error_message(str(exc))) from exc

    # Subscription quota is not API-budget spend: claim the intent
    # (a lost response must not spend quota twice) with no global
    # budget reservation.
    return await run_single_call_once(
        user.id, scope=f"fit-subscription-{cli_id[:64]}",
        label="subscription ask", kind="fit",
        key=payload.idempotency_key, produce=_produce)
