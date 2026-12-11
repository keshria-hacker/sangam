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
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid

import httpx
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from .. import llm
from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..model_fit import (
    CATALOGUE,
    ModelBenchmark,
    detect_hardware,
    recommend,
    run_benchmark,
    score_provider_models,
)
from .common import router

logger = logging.getLogger(__name__)

OLLAMA_UNREACHABLE = (
    "Ollama is not reachable on this machine. Start it with `ollama serve` "
    "and download a model, or use a cloud key instead."
)

_PULLS: dict[str, dict] = {}
_PULL_LOCK = threading.Lock()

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
        async with httpx.AsyncClient(timeout=3) as client:
            resp = await client.get(f"{_ollama_base()}/api/tags")
            resp.raise_for_status()
            tags = resp.json().get("models") or []
            return {"reachable": True, "models": len(tags)}
    except Exception as exc:  # noqa: BLE001
        return {"reachable": False, "models": 0, "error": str(exc)[:200]}


def _ollama_base() -> str:
    return settings.OLLAMA_BASE_URL.rstrip("/")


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


async def _latest_benchmarks(db: AsyncSession) -> dict[str, float]:
    """Latest measured tok/s per model id (provider-usage or
    estimated-words rows both count as stored measurements; the
    route labels them measured because a real run produced them,
    and model_fit marks the speed source accordingly)."""
    try:
        res = await db.execute(
            select(ModelBenchmark).order_by(ModelBenchmark.created_at.desc()).limit(200)
        )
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
                             max_context: int | None) -> dict:
    """Shared POST/GET recommend payload so the two shapes cannot drift."""
    hardware = await _cached_hardware()
    benchmarks = await _latest_benchmarks(db)
    return {
        "hardware": hardware,
        "recommendations": recommend(hardware, use_case, max_context,
                                     benchmarks=benchmarks),
        "measured_from_benchmarks": sorted(benchmarks),
    }


@router.post("/models/recommend")
async def recommend_models(payload: RecommendIn, db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    return await _recommend_payload(db, payload.use_case, payload.max_context)


@router.get("/models/recommend")
async def recommend_models_get(use_case: str | None = None,
                               max_context: int | None = None,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Scriptable recommend-JSON (P3-19): the same ranked payload as
    POST /models/recommend, via query params, for curl/agents."""
    return await _recommend_payload(db, use_case, max_context)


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
    benchmarks = await _latest_benchmarks(db)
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
    session_id: str | None = None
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


class BenchmarkIn(BaseModel):
    model_id: str | None = None
    prompt: str = "Say hello in one short sentence."
    max_tokens: int | None = 64
    allow_remote: bool = False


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
    stream_model_id = f"ollama::{model_name}" if is_local else model_id
    messages = [{"role": "user", "content": payload.prompt}]
    try:
        result = await run_benchmark(
            llm.stream_completion(stream_model_id, messages, db, max_tokens=payload.max_tokens, user_id=user.id, routing_rules=False)
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"Benchmark failed: {exc}") from exc
    row = ModelBenchmark(
        id=uuid.uuid4().hex[:12],
        model_id=model_id,
        prompt=payload.prompt,
        ttft_s=result["ttft_s"],
        tokens=result["tokens"],
        duration_s=result["duration_s"],
        tok_per_s=result["tok_per_s"],
        token_source=result["token_source"],
    )
    db.add(row)
    await db.commit()
    return {"model_id": model_id, **result}


@router.get("/models/benchmarks")
async def list_benchmarks(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    res = await db.execute(
        select(ModelBenchmark).order_by(ModelBenchmark.created_at.desc()).limit(50)
    )
    rows = res.scalars().all()
    return {"benchmarks": [
        {
            "id": r.id, "model_id": r.model_id, "prompt": r.prompt,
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
        _PULLS[pull_id].update(status=status, detail=detail[:500])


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
    thread = threading.Thread(target=_pull_worker, args=(pull_id, model), daemon=True)
    try:
        thread.start()
    except RuntimeError as exc:
        _update_pull(pull_id, "error", "Could not start the download worker.")
        raise HTTPException(status_code=503, detail="Could not start the download worker.") from exc
    return {"id": pull_id, "model": model, "status": "pulling"}


@router.get("/models/ollama/pulls/{pull_id}")
async def ollama_pull_status(pull_id: str, user=Depends(get_current_user)):
    with _PULL_LOCK:
        rec = _PULLS.get(pull_id)
        # SG-0010 (D-UIP2-1): a pull id is a per-account poll handle —
        # another account gets the same 404 as an unknown id.
        if not rec or rec.get("user_id") != user.id:
            raise HTTPException(status_code=404, detail="Unknown pull id")
        return {k: v for k, v in rec.items() if k != "user_id"}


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
        raise HTTPException(status_code=502, detail=f"Ollama delete failed: {resp.text[:200]}")
    return {"model": model, "deleted": True}


# ------------------------------------------------- P3-76 local serve adapters
# LM Studio / vLLM serve actions alongside Ollama (D-P3-76-2): both are
# OpenAI-compatible local servers, so one seam probes /models and runs
# a tiny /chat/completions test. Honest unavailable (503) when the
# server does not answer — never a fake "served" state, and Sangam
# never starts these servers itself.

LOCAL_SERVE_ENGINES = {
    "lm-studio": ("LM Studio", "LM_STUDIO_BASE_URL",
                  "Start LM Studio, load a model, and enable its local server."),
    "vllm": ("vLLM", "VLLM_BASE_URL",
             "Start a vLLM OpenAI-compatible server for the model first."),
}


class LocalServeIn(BaseModel):
    model: str = Field(default="", max_length=200)


@router.get("/models/local-engines")
async def local_engines(user=Depends(get_current_user)):
    """Reachability of the local serve engines (Ollama/LM Studio/vLLM)."""
    out = {"ollama": await _probe_ollama()}
    for engine, (label, setting, _hint) in LOCAL_SERVE_ENGINES.items():
        base = getattr(settings, setting).rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                resp = await client.get(f"{base}/models")
                resp.raise_for_status()
                models = [m.get("id") for m in resp.json().get("data") or []
                          if isinstance(m, dict) and m.get("id")]
            out[engine] = {"label": label, "reachable": True, "models": models}
        except Exception as exc:  # noqa: BLE001 — unreachable is the honest state
            out[engine] = {"label": label, "reachable": False, "models": [],
                           "error": str(exc)[:200]}
    return {"engines": out}


@router.post("/models/{engine}/serve")
async def local_serve(engine: str, payload: LocalServeIn,
                      user=Depends(get_current_user)):
    """Serve & test via LM Studio or vLLM: prove the named (or first
    loaded) model answers a tiny completion. 503 when unavailable."""
    spec = LOCAL_SERVE_ENGINES.get(engine)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown local engine: {engine}")
    label, setting, hint = spec
    base = getattr(settings, setting).rstrip("/")
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(f"{base}/models")
            resp.raise_for_status()
            models = [m.get("id") for m in resp.json().get("data") or []
                      if isinstance(m, dict) and m.get("id")]
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=503,
            detail=f"{label} is not reachable at {base}. {hint}") from exc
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
        async with httpx.AsyncClient(timeout=30) as client:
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
            detail=f"{label} is not reachable at {base}. {hint}") from exc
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
