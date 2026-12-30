"""api_routes/deep_routes.py — HTTP surface for the Wave-2 deep-read modules.

Thin authenticated wrappers only; all logic lives in the modules they
wrap (council_mode, teams/debate, hive, hook_monitor, phone_approval,
worktrees, skills/creator, skills/importer, persona_registry,
lesson_player). Importing this module registers the handlers on the
shared router (parent imports it from api.py).

Safety notes:
- Council/debate are reasoning-only (no tools, no approval conflict).
- Worktree repo/parent/run paths must resolve under the agent
  workspace root; commands run argv-only, never through a shell.
- Skill-creator drafts live under workspace/skill-drafts/<name> only;
  client-supplied paths are never honored.
- Phone tokens are good for exactly one approval decision, never
  account access (see phone_approval).
- Debate runs are bounded (<=8 personas, <=6 rounds) and run as a
  background job with a stop flag; the estimate endpoint must be
  called first so the UI can show cost before starting.
- P34-AUTO-AGENT: debate and council deliberation spent the model
  (debate up to 49 calls, council up to 3x panel + 3) with no
  client idempotency key and no budget gate — a double-click, a
  lost response, or a restored draft ran and spent again (council
  also appended a second outcome-ledger entry). Both now reserve
  the worst case against the global budget first (a refusal burns
  no intent and tells no concurrent twin a phantom run started),
  then claim the intent; a replay returns the original stored
  result, secret-scrubbed, from the durable run record
  (kind="team") even after the in-memory debate job is gone.
  Usage is not reported by the completer, so reservations settle
  at zero (team precedent) — the gate bounds the start.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import os
import re
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic
from typing import Annotated, Any

from backend.hive import BREAKER_LEVELS, Breaker
from backend.json_store import atomic_update
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictBool, StringConstraints, field_validator
from starlette.concurrency import run_in_threadpool

from ..auth import get_current_user
from ..contracts import plain_failure_message
from ..database import get_db
from ..feature_flags import is_enabled

# D-STAB6-5: imported at module top level (not lazily inside the
# handlers) so these modules' tables register with Base.metadata when
# backend.api is imported — startup create_all then creates
# hook_approvals / phone_approval_tokens. Both modules import only
# database/token_hash + stdlib, so there is no import cycle.
from ..hook_monitor import ApprovalQueue, default_queue_path
from ..phone_approval import PhoneApprovalStore, default_phone_store_path
from ..run_guardrails import (
    claim_run_idempotency,
    clean_client_idempotency_key,
    complete_run_idempotency,
    release_run_idempotency,
    reserve_budget,
    settle_budget_reservations,
    worst_case_estimate,
)
from ..run_history import (
    RunOutcome,
    append_step,
    begin_run,
    close_run,
    load_replay_run,
    scrub_replay_value,
)
from .common import router


# ---------------------------------------------------------------- helpers
def _dump(obj: Any) -> Any:
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    if dataclasses.is_dataclass(obj):
        return dataclasses.asdict(obj)
    return str(obj)


def _workspace_root() -> Path:
    from ..tools.builtin import _get_workspace_root

    return _get_workspace_root()


def _contained(path: str | Path) -> Path:
    root = _workspace_root()
    cand = (root / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    try:
        cand.relative_to(root)
    except ValueError:
        raise HTTPException(422, "Path must stay inside the workspace root.") from None
    return cand


async def _resolve_model_id(db: Any, model: str | None, user_id: str | None = None) -> str:
    """Resolve the deep model id once (SG-0139, D-SN-13).

    Mirrors ``_completer``'s resolution (payload model or the
    configured default) so the recipient recorded on a deliberation
    or debate job is the model the question is actually sent to.
    Raises the same 422 ``_completer`` raises when no model exists.
    """
    from ..llm import default_model_id

    model_id = model or await default_model_id(db, user_id=user_id)
    if not model_id:
        raise HTTPException(422, "No model configured.")
    return model_id


async def _completer(db: Any, model: str | None, user_id: str | None = None):
    from ..llm import default_model_id, stream_completion

    model_id = model or await default_model_id(db, user_id=user_id)
    if not model_id:
        raise HTTPException(422, "No model configured.")

    async def complete(messages: list[dict[str, str]]) -> str:
        parts: list[str] = []
        async for chunk in stream_completion(model_id, messages, db, temperature=0.7, user_id=user_id):
            parts.append(chunk if isinstance(chunk, str) else (getattr(chunk, "text", None) or ""))
        return "".join(parts)

    return complete


# ---------------------------------------------------------------- P34 claim
# Debate + council: reserve first, then claim. Reserving first means
# a budget refusal burns no intent and a concurrent same-key twin
# is never told a run started that then refuses; the twin that
# loses the claim settles its own reservation at zero and replays
# the winner. A claim that cannot be decided fails closed (503).
async def _reserve_deep(user_id: str, text: str, steps: int,
                        model_id: str):
    estimate = worst_case_estimate(text, steps=max(1, steps),
                                   model_id=model_id)
    verdict = await reserve_budget(
        user_id, "global", None,
        estimated_tokens=estimate["estimated_tokens"],
        estimated_cost_usd=estimate["estimated_cost_usd"])
    if not verdict.allowed:
        raise HTTPException(status_code=429, detail=verdict.reason)
    return verdict.reservation_ids


async def _claim_deep(user_id: str, scope: str, key: str | None,
                      resource_id: str, reservation_ids):
    if not key:
        return None, True
    try:
        return await claim_run_idempotency(
            user_id, scope, key, resource_id=resource_id)
    except RuntimeError as exc:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        raise HTTPException(status_code=503, detail=str(exc)) from exc


_STORED_CHUNK = 1800


def _stored_steps(tool: str, payload: dict) -> list[dict]:
    """Chunk one result dict into recorded steps for stored replay.

    Scrubbed BEFORE chunking: a labelled secret split across a
    chunk boundary would otherwise reassemble on replay. The
    record caps (2,000/step, 50,000/run) bound it like team runs;
    an over-cap result replays as the plain deduplicated marker
    with its status instead of a partial dict."""
    text = scrub_replay_value(json.dumps(payload, default=str))
    steps: list[dict] = []
    for start in range(0, len(text), _STORED_CHUNK):
        append_step(steps, {"kind": "tool_result", "tool": tool,
                            "content": text[start:start + _STORED_CHUNK]})
    return steps


async def _load_stored(user_id: str, run_id: str | None,
                       tool: str) -> tuple[dict | None, dict | None]:
    """(stored payload, run record) for a replay, owner-scoped."""
    run = await load_replay_run(user_id, run_id)
    if not run:
        return None, None
    chunks = [s.get("content") or "" for s in run.get("steps", [])
              if s.get("tool") == tool]
    if not chunks:
        return None, run
    try:
        payload = json.loads("".join(chunks))
    except (ValueError, TypeError):
        return None, run
    return (payload if isinstance(payload, dict) else None), run


def _hive_root() -> Path:
    root = Path(os.environ.get("SANGAM_HIVE_ROOT", "")) if os.environ.get("SANGAM_HIVE_ROOT") else _workspace_root() / "hive"
    return root


def _hive():
    from ..hive import Hive

    return Hive(_hive_root())


def _hook_queue_path() -> str | Path | None:
    """Shared hook-queue store path (D-STAB14-1).

    The hook-monitor CLI enqueues into ``ApprovalQueue(SANGAM_HOOK_QUEUE_PATH)``
    while these HTTP routes decide — both sides must read the SAME file, or the
    queue is split across the process boundary. That was the batch-6 D-STAB6-7
    bug: a fresh in-memory store per call, so a token issued by one HTTP call
    was unknown to the next call's store. Default is the shared helper
    (``hook_monitor.default_queue_path`` — the server data dir next to
    ``sangam.db``; ``mainfiles/history/`` is gitignored). Both sides call the
    one helper: a second copy of the path computation drifted once already
    (D-STAB14-9 — ``api_routes`` is one level deeper than ``backend/``).
    """
    return os.environ.get("SANGAM_HOOK_QUEUE_PATH") or default_queue_path()


def _phone_store_path() -> str | Path | None:
    """Shared phone-token store path (D-STAB14-1). Same sharing rule as the
    queue: issue and consume are separate HTTP calls, so they must reload one
    file. Env var is new (no CLI writer exists for phone tokens). Default is
    the shared helper (``phone_approval.default_phone_store_path``)."""
    return os.environ.get("SANGAM_PHONE_APPROVAL_PATH") or default_phone_store_path()


def _queue():
    return ApprovalQueue(_hook_queue_path())


def _phone_store():
    return PhoneApprovalStore(_phone_store_path())


def _breaker_state_path() -> Path:
    return _hive_root() / "breaker.json"


def _breaker_level(unhealthy: bool, reason: str) -> dict[str, Any]:
    # D-OPT9-3: this was a plain read_text + plain write_text on every
    # tick — two concurrent ticks could interleave and lose a beat
    # (same lost-update class as the hook queue / phone tokens). The
    # beat is now a locked read-modify-write via json_store: the level
    # advances exactly once per call, from the freshly-read state.
    path = _breaker_state_path()

    def _mutate(raw: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        data = raw if isinstance(raw, dict) else {}
        level = data.get("level", "healthy")
        if level not in BREAKER_LEVELS:
            level = "healthy"  # garbage level: same fallback as a corrupt file
        hard_stop = bool(data.get("hard_stop", False))
        breaker = Breaker(hard_stop=hard_stop, level=level)
        new_level = breaker.beat(unhealthy=unhealthy, reason=reason)
        new_data = {"level": new_level, "hard_stop": hard_stop,
                    "last_reason": reason,
                    "at": datetime.now(UTC).isoformat()}
        return new_data, {"level": new_level, "action": breaker.action,
                          "stopped": breaker.stopped}

    _, result = atomic_update(path, _mutate, default={})
    return result


# ---------------------------------------------------------------- council
class DeliberateIn(BaseModel):
    # P34-AUTO-AGENT: flood bounds at the door (question was
    # unbounded and re-sent to every lens every round).
    question: str = Field(min_length=1, max_length=20000)
    domain_seat: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=200)
    profile: str = Field(default="classic", max_length=100)
    members: list[Annotated[str, StringConstraints(
        min_length=1, max_length=100)]] | None = Field(
        default=None, max_length=16)
    chairman: bool = False  # distinct Chairman synthesis step
    mode: str = Field(default="full", max_length=20)
    # One key per user intent; a replay returns the original
    # deliberation instead of spending and ledger-appending again.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


async def _validate_council(payload: DeliberateIn, db: Any,
                            user_id: str):
    """Pre-effect council validation; a refusal burns no intent.

    Returns (lenses, panel_name, mode, domain_seat, model_id).
    Raises ValueError (422 at the route) or the model resolver's
    HTTPException when no model is configured."""
    from ..council_mode import (
        COUNCIL_MODES,
        lock_domain_seat,
        select_panel,
    )
    from ..teams.definitions import get_council_lenses

    if not payload.question.strip():
        raise ValueError("Empty question.")
    if payload.members and len(set(payload.members)) != len(payload.members):
        raise ValueError("Council members must not repeat; a repeated "
                         "lens would vote and spend twice.")
    mode = (payload.mode or "full").lower()
    if mode not in COUNCIL_MODES:
        raise ValueError(f"Unknown council mode: {payload.mode!r} "
                         f"(known: {', '.join(COUNCIL_MODES)})")
    lenses, panel_name = select_panel(
        get_council_lenses(), profile=payload.profile,
        members=payload.members)
    # D-STAB12-7: the mode constrains the panel size (duo = 2,
    # triad = 3); a mismatch is a 422, never a silent trim.
    if mode == "duo" and len(lenses) != 2:
        raise ValueError("Duo mode needs a 2-lens panel "
                         "(use a duo-* profile or members=[...2...]).")
    if mode == "triad" and len(lenses) != 3:
        raise ValueError("Triad mode needs a 3-lens panel "
                         "(use the classic profile or members=[...3...]).")
    if payload.domain_seat and payload.domain_seat not in {
            lens.id for lens in lenses}:
        raise ValueError("domain_seat must be a panel member")
    # Domain seat locked BEFORE any analysis (council STEP 0); an
    # explicit domain_seat wins, otherwise lock from the question.
    domain_seat = payload.domain_seat or lock_domain_seat(
        payload.question, lenses)
    # SG-0139 (D-SN-13): resolve the recipient once; the same id
    # builds the completer and is returned as the recipient.
    model_id = await _resolve_model_id(db, payload.model,
                                       user_id=user_id)
    return lenses, panel_name, mode, domain_seat, model_id


@router.post("/teams/council/deliberate")
async def council_deliberate(payload: DeliberateIn, db: Any = Depends(get_db), user: Any = Depends(get_current_user)):
    from ..council_mode import OutcomeLedger, deliberate
    from ..llm import recipient_for_model

    try:
        lenses, panel_name, mode, domain_seat, model_id = \
            await _validate_council(payload, db, user.id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    # Worst case: round 1 + round 2 + one enforcement re-prompt per
    # lens + final (+retry) + chairman. Reserve, then claim.
    reservation_ids = await _reserve_deep(
        user.id, payload.question, 3 * len(lenses) + 3, model_id)
    minted_run_id = f"run-{uuid.uuid4().hex[:12]}"
    claim, is_new = await _claim_deep(
        user.id, "team-council", payload.idempotency_key,
        minted_run_id, reservation_ids)
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        stored, run = await _load_stored(
            user.id, claim.get("resource_id"), "council-result")
        if stored is not None:
            return {**stored, "run_id": claim.get("resource_id"),
                    "deduplicated": True,
                    "detail": "This council run already ran, so it "
                              "was not run again. Showing the "
                              "original deliberation."}
        status = (run or {}).get("status") or claim.get("outcome") or (
            "error" if claim.get("status") == "failed" else "running")
        if status == "running":
            # Plain 409, not a fake empty verdict the chat would
            # persist: the draft is restored and the same intent
            # key replays the stored verdict once it lands.
            return JSONResponse(status_code=409, content={
                "deduplicated": True, "status": "running",
                "run_id": claim.get("resource_id"),
                "detail": "This council run already started, so it "
                          "was not started again. Try again in a "
                          "moment to see its verdict."})
        return JSONResponse(status_code=502, content={
            "deduplicated": True, "status": status,
            "run_id": claim.get("resource_id"),
            "detail": (run or {}).get("error") or claim.get("detail")
            or "This council run already ran and did not finish, "
               "so it was not run again."})
    claim_id = claim["id"] if claim else None
    run_id = await begin_run(
        user_id=user.id, kind="team",
        title=f"Council — {payload.question}", model=model_id,
        run_id=minted_run_id)
    status, error, out = "done", None, None
    try:
        result = await deliberate(
            payload.question, lenses,
            await _completer(db, model_id, user_id=user.id),
            domain_seat=domain_seat, chairman=payload.chairman,
            profile=panel_name, mode=mode)
        # Persist the verdict + an outcome-ledger entry, exactly
        # once under the claim. Kill criteria are verdict-specific
        # (Batch 13); the verdict stands unless new evidence
        # overturns its strongest argument, reviewed by the date.
        review_date = (datetime.now(UTC) + timedelta(days=30)
                       ).date().isoformat()
        winner = result.tally.winner or "no consensus"
        kill_criteria = (
            f"Verdict '{winner}' is overturned if new evidence "
            f"contradicts its strongest argument; review by "
            f"{review_date}.")
        entry = OutcomeLedger(_hive_root() / "outcomes.json").record(
            prediction=result.verdict, owner=user.id,
            review_date=review_date, kill_criteria=kill_criteria)
        out = result.to_dict()
        out["consensus"] = result.tally.consensus
        out["split"] = not result.tally.consensus
        out["ledger_entry_id"] = entry.id
        out["kill_criteria"] = kill_criteria
        out["review_date"] = review_date
        out["recipient"] = recipient_for_model(model_id)
        # PROG-PREOWNER-02: name the one model every lens used.
        from ..council_mode import panel_truth
        out["panel_truth"] = panel_truth(lenses, model_id)
    except Exception as exc:  # recorded, then plain refusal
        status, error = "error", plain_failure_message(
            exc, "That council run could not finish. Your question "
            "was kept — try again, or pick another model.")
        raise HTTPException(502, error) from exc
    finally:
        await close_run(
            run_id, user.id,
            RunOutcome(status=status, error=error,
                       steps=_stored_steps("council-result", out)
                       if out is not None else []), {})
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await complete_run_idempotency(
            claim_id, "done" if status == "done" else "failed",
            resource_id=minted_run_id, outcome=status,
            detail=error or "")
    return {**out, "run_id": minted_run_id, "deduplicated": False}


@router.get("/teams/council/lenses")
async def council_lenses(user: Any = Depends(get_current_user)):
    """The grounded lens library: method, blind spot and response
    contract per seat. The classic panel is the first three."""
    from ..council_mode import PANEL_PROFILES, POLARITY_PAIRS
    from ..teams.definitions import get_council_lenses

    return {"lenses": [{
        "id": lens.id, "role": lens.role, "method": lens.method,
        "blind_spot": lens.blind_spot, "contract": lens.contract,
    } for lens in get_council_lenses()],
        "profiles": {k: list(v) for k, v in PANEL_PROFILES.items()},
        "polarity_pairs": [list(pair) for pair in POLARITY_PAIRS]}


class DryRouteIn(BaseModel):
    question: str = Field(min_length=1, max_length=20000)
    profile: str = Field(default="classic", max_length=100)
    members: list[Annotated[str, StringConstraints(
        min_length=1, max_length=100)]] | None = Field(
        default=None, max_length=16)
    mode: str = Field(default="full", max_length=20)
    models: list[Annotated[str, StringConstraints(
        min_length=1, max_length=200)]] | None = Field(
        default=None, max_length=16)
    domain_seat: str | None = Field(default=None, max_length=100)


@router.post("/teams/council/dry-route")
async def council_dry_route(payload: DryRouteIn,
                            user: Any = Depends(get_current_user)):
    """Dry-route preview: panel, domain seat, hypothetical seat
    distribution across supplied models and polarity separation —
    no model is called. A real run uses one model for every lens;
    the distribution is preview only, never executed routing."""
    from ..council_mode import (
        COUNCIL_MODES,
        dry_route_preview,
        select_panel,
    )
    from ..teams.definitions import get_council_lenses

    try:
        mode = (payload.mode or "full").lower()
        if mode not in COUNCIL_MODES:
            raise ValueError(f"Unknown council mode: {payload.mode!r}")
        lenses, panel_name = select_panel(
            get_council_lenses(), profile=payload.profile,
            members=payload.members)
        if mode == "duo" and len(lenses) != 2:
            raise ValueError("Duo mode needs a 2-lens panel.")
        if mode == "triad" and len(lenses) != 3:
            raise ValueError("Triad mode needs a 3-lens panel.")
        if payload.domain_seat and payload.domain_seat not in {
                lens.id for lens in lenses}:
            raise ValueError("domain_seat must be a panel member")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return dry_route_preview(
        payload.question, lenses, profile=panel_name, mode=mode,
        models=payload.models, domain_seat=payload.domain_seat)


# ---------------------------------------------------------------- debate
class DebateEstimateIn(BaseModel):
    persona_count: int = Field(ge=1, le=8)
    rounds: int = Field(ge=1, le=6)
    cost_per_call_usd: float = Field(
        default=0.0, ge=0, allow_inf_nan=False)


@router.post("/teams/debate/estimate")
async def debate_estimate(payload: DebateEstimateIn, user: Any = Depends(get_current_user)):
    from ..teams.debate import estimate_debate_cost

    try:
        return estimate_debate_cost(payload.persona_count, payload.rounds, payload.cost_per_call_usd).to_dict()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


_DEBATE_JOBS: dict[str, dict[str, Any]] = {}
_MAX_DEBATE_JOBS = 256


def _remember_debate_job(job_id: str, job: dict) -> None:
    """Register a debate job, bounding the in-memory store (P9-BACKEND).

    Finished jobs are evicted oldest-first past the cap; a running job
    is never evicted (its stop control / poll must keep working), so a
    burst of concurrent debates may briefly exceed the cap rather than
    lose a live job.
    """
    _DEBATE_JOBS[job_id] = job
    while len(_DEBATE_JOBS) > _MAX_DEBATE_JOBS:
        victim = next((jid for jid, j in _DEBATE_JOBS.items()
                       if j.get("status") != "running"), None)
        if victim is None:
            break
        del _DEBATE_JOBS[victim]


class DebateRunIn(BaseModel):
    # P34-AUTO-AGENT: flood bounds at the door (topic was unbounded
    # and re-sent with the growing transcript every turn).
    topic: str = Field(min_length=1, max_length=8000)
    persona_ids: list[Annotated[str, StringConstraints(
        min_length=1, max_length=100)]] = Field(
        min_length=1, max_length=8)
    rounds: int = Field(default=3, ge=1, le=6)
    model: str | None = Field(default=None, max_length=200)
    cost_per_call_usd: float = Field(
        default=0.0, ge=0, allow_inf_nan=False)
    # One key per user intent; a replay returns the original job
    # and its stored result instead of debating (and spending) again.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


async def _run_debate_job(job_id: str, payload: DebateRunIn, stop: threading.Event,
                          user_id: str | None = None) -> None:
    from ..database import AsyncSessionLocal
    from ..persona_registry import load_personas
    from ..teams.debate import run_debate

    job = _DEBATE_JOBS[job_id]
    # P34 claim/reservation/recipient/estimate ride on the job dict
    # so this runner's signature stays the one callers/tests know.
    claim_id = job.get("_claim_id")
    reservation_ids = job.get("_reservation_ids") or ()
    recipient = job.get("recipient")
    estimate = job.get("_estimate")
    # Fresh session: the request-scoped db closes when the 202 returns.
    status, error, result_dict = "done", None, None
    try:
        from types import SimpleNamespace

        personas = load_personas()
        selected = []
        for pid in payload.persona_ids:
            if pid not in personas:
                raise ValueError(f"Unknown persona: {pid}")
            p = personas[pid]
            # Debate reads slug/name/system_prompt; the registry stores
            # id/name/body — adapt instead of letting it fall back to a
            # generic "You are <name>." prompt and a dataclass repr.
            selected.append(SimpleNamespace(slug=p.id, name=p.name,
                                            system_prompt=p.body or p.description))
        async with AsyncSessionLocal() as db:
            completer = await _completer(db, payload.model, user_id=user_id)
            result = await run_debate(payload.topic, selected, payload.rounds, completer,
                                      coordinator_prompt=(
                                          "You are the debate coordinator. Synthesize the "
                                          "transcript so far into a fair summary, keeping "
                                          "disagreements visible rather than smoothing them away."),
                                      cost_per_call_usd=payload.cost_per_call_usd, stop_flag=stop)
        result_dict = _dump(result)
        job["status"] = "done"
        job["result"] = result_dict
    except Exception as exc:  # job surface must never hang
        status = "error"
        # Secret-scrubbed: a provider error can carry a labelled
        # credential and the job error is served back on poll.
        error = plain_failure_message(
            exc, "That debate could not finish. Your topic was "
            "kept — try again, or pick another model.")
        job["status"] = "failed"
        job["error"] = error
    finally:
        # Durable stored result (kind="team", run id = job id) so a
        # replay / poll after eviction or restart answers from the
        # record, scrubbed, instead of re-running. Usage is
        # unreported, so the reservation settles at zero.
        stored = {"result": result_dict, "recipient": recipient,
                  "estimate": estimate} if result_dict is not None else None
        await close_run(
            job_id, user_id or "",
            RunOutcome(status=status, error=error,
                       steps=_stored_steps("debate-result", stored)
                       if stored is not None else []), {})
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await complete_run_idempotency(
            claim_id, "done" if status == "done" else "failed",
            resource_id=job_id,
            outcome="done" if status == "done" else "failed",
            detail=error or "")


async def _debate_replay(claim: dict, user_id: str,
                         recipient: Any, estimate: dict) -> dict:
    """Answer a replayed debate intent from the original job/record."""
    job_id = claim.get("resource_id")
    job = _DEBATE_JOBS.get(job_id or "")
    if job is not None and job.get("user_id") == user_id:
        return {"job_id": job_id, "status": job["status"],
                "recipient": job.get("recipient") or recipient,
                "estimate": estimate, "deduplicated": True,
                "result": scrub_replay_value(job.get("result")),
                "error": scrub_replay_value(job.get("error")),
                "detail": "This debate already started, so it was "
                          "not started again." if job["status"] == "running"
                          else "This debate already ran, so it was "
                               "not run again. Showing the original."}
    stored, run = await _load_stored(user_id, job_id, "debate-result")
    if stored is not None:
        return {"job_id": job_id, "status": "done",
                "recipient": stored.get("recipient") or recipient,
                "estimate": stored.get("estimate") or estimate,
                "deduplicated": True, "result": stored.get("result"),
                "error": None,
                "detail": "This debate already ran, so it was not "
                          "run again. Showing the original."}
    status = (run or {}).get("status") or claim.get("outcome") or (
        "failed" if claim.get("status") == "failed" else "running")
    if status in ("error", "interrupted", "cancelled"):
        status = "failed"
    return {"job_id": job_id, "status": status,
            "recipient": recipient, "estimate": estimate,
            "deduplicated": True, "result": None,
            "error": (run or {}).get("error") or claim.get("detail")
            or None,
            "detail": "This debate already started, so it was not "
                      "started again." if status == "running" else
                      "This debate already ran, so it was not run "
                      "again."}


@router.post("/teams/debate/run", status_code=202)
async def debate_run(payload: DebateRunIn, db: Any = Depends(get_db), user: Any = Depends(get_current_user)):
    from ..llm import recipient_for_model
    from ..persona_registry import load_personas
    from ..teams.debate import estimate_debate_cost

    # Pre-effect validation first: a refusal here burns no intent.
    try:
        if not payload.topic.strip():
            raise ValueError("Empty topic.")
        if len(set(payload.persona_ids)) != len(payload.persona_ids):
            raise ValueError("Debate personas must not repeat; a "
                             "repeated persona would speak and "
                             "spend twice.")
        estimate = estimate_debate_cost(
            len(payload.persona_ids), payload.rounds,
            payload.cost_per_call_usd).to_dict()
        personas = load_personas()
        for pid in payload.persona_ids:
            if pid not in personas:
                raise HTTPException(422, f"Unknown persona: {pid}")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    # SG-0139 (D-SN-13): resolve the recipient BEFORE the background
    # task starts, so the job record names the model the topic is
    # actually sent to. No model fails fast with the same 422 the
    # completer would raise inside the task.
    model_id = await _resolve_model_id(db, payload.model, user_id=user.id)
    recipient = recipient_for_model(model_id)
    # Budget gate (was missing entirely): reserve the worst case —
    # personas x rounds + synthesis — before any model call, then
    # claim the intent naming the job id minted here.
    reservation_ids = await _reserve_deep(
        user.id, payload.topic,
        len(payload.persona_ids) * payload.rounds + 1, model_id)
    job_id = f"deb-{uuid.uuid4().hex[:12]}"
    claim, is_new = await _claim_deep(
        user.id, "team-debate", payload.idempotency_key, job_id,
        reservation_ids)
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        return await _debate_replay(claim, user.id, recipient, estimate)
    claim_id = claim["id"] if claim else None
    stop = threading.Event()
    # SG-0010 (D-UIP2-1): the job records its owner at creation; both
    # GET endpoints 404 for any other account (no-leak discipline).
    _remember_debate_job(job_id, {"status": "running", "result": None,
                                  "error": None, "_stop": stop,
                                  "user_id": user.id,
                                  "recipient": recipient,
                                  "_claim_id": claim_id,
                                  "_reservation_ids": reservation_ids,
                                  "_estimate": estimate})
    try:
        await begin_run(user_id=user.id, kind="team",
                        title=f"Debate — {payload.topic}",
                        model=model_id, run_id=job_id)
        asyncio.create_task(_run_debate_job(
            job_id, payload, stop, user_id=user.id))
    except Exception:
        # Nothing started: settle, release the intent, drop the job.
        _DEBATE_JOBS.pop(job_id, None)
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise
    return {"job_id": job_id, "status": "running",
            "recipient": recipient, "estimate": estimate,
            "deduplicated": False}


async def _stored_debate_job(job_id: str, user_id: str) -> dict | None:
    """Poll answer from the durable record after eviction/restart."""
    if not job_id.startswith("deb-"):
        return None
    stored, run = await _load_stored(user_id, job_id, "debate-result")
    if stored is not None:
        return {"job_id": job_id, "status": "done",
                "result": stored.get("result"), "error": None,
                "recipient": stored.get("recipient")}
    if run is None or run.get("kind") != "team":
        return None
    status = run.get("status") or "running"
    if status in ("error", "interrupted", "cancelled"):
        status = "failed"
    elif status not in ("running", "done"):
        return None
    return {"job_id": job_id, "status": status, "result": None,
            "error": run.get("error") or None, "recipient": None}


@router.get("/teams/debate/jobs/{job_id}")
async def debate_job(job_id: str, request: Request = None,
                     user: Any = Depends(get_current_user)):
    # FIX49-D: conditional poll — the Teams screen re-checks a
    # running debate every 2 s and re-downloaded the identical
    # answer each tick (90 B running; the whole transcript on a
    # repeat done poll). Unchanged answers 304/0 B now; any
    # status/result change ships the full body in the same
    # response (the studio/monitor precedent).
    from ..conditional_json import conditional_json

    job = _DEBATE_JOBS.get(job_id)
    if job is None or job.get("user_id") != user.id:
        stored = await _stored_debate_job(job_id, user.id)
        if stored is None:
            raise HTTPException(404, "Unknown debate job.")
        return conditional_json(request, stored)
    return conditional_json(request, {
        "job_id": job_id, "status": job["status"],
        "result": job["result"], "error": job["error"],
        "recipient": job.get("recipient")})


@router.get("/teams/debate/jobs/{job_id}/report")
async def debate_job_report(job_id: str, user: Any = Depends(get_current_user)):
    """Closing report for a finished debate: position ledger,
    quoted disagreements, and what would change the synthesis.
    Caps and cost behaviour are unchanged; this only reads a
    finished job's stored transcript."""
    from ..teams.debate import closing_report

    job = _DEBATE_JOBS.get(job_id)
    if job is None or job.get("user_id") != user.id:
        stored = await _stored_debate_job(job_id, user.id)
        if stored is None:
            raise HTTPException(404, "Unknown debate job.")
        job = stored
    if job["status"] != "done" or not job["result"]:
        return {"job_id": job_id, "status": job["status"],
                "report": None, "note": "Report is available once the debate finishes."}
    result = job["result"]
    return {"job_id": job_id, "status": "done",
            "report": closing_report(result.get("topic", ""), result.get("synthesis", ""),
                                     result.get("transcript", []))}


class DebateScenarioIn(BaseModel):
    topic: str = Field(min_length=1, max_length=8000)
    variables: list[Annotated[str, StringConstraints(
        min_length=1, max_length=500)]] = Field(
        min_length=1, max_length=3)


@router.post("/teams/debate/scenarios")
async def debate_scenarios(payload: DebateScenarioIn, user: Any = Depends(get_current_user)):
    """Scenario branches for a debate topic: 1-3 injected variables,
    each stated as an assumption. Over-cap is refused, not trimmed."""
    from ..teams.debate import scenario_branches

    try:
        return {"topic": payload.topic, "branches": scenario_branches(payload.topic, payload.variables)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/teams/debate/jobs/{job_id}/stop")
async def debate_job_stop(job_id: str, user: Any = Depends(get_current_user)):
    job = _DEBATE_JOBS.get(job_id)
    # P9-BACKEND: same owner gate as both GETs — another account must
    # not stop (or learn the status of) someone else's debate.
    if job is None or job.get("user_id") != user.id:
        raise HTTPException(404, "Unknown debate job.")
    job["_stop"].set()
    return {"job_id": job_id, "status": job["status"], "stopped": True}


# ---------------------------------------------------------------- hive
class HiveAgentIn(BaseModel):
    agent_id: str
    role: str
    cwd: str = ""
    session: str = ""
    identity: str = ""


class HiveMessageIn(BaseModel):
    sender: str
    recipient: str
    subject: str
    body: str
    reply_expected: StrictBool = False  # FIX50-B
    broadcast: StrictBool = False  # FIX50-B


def _hive_visible_agent(hive: Any, agent_id: str, user: Any) -> Any:
    """FIX19-BACKEND: a stamped hive agent is its owner's alone —
    another account gets the same 404 as an unknown agent, for
    archive and both mailboxes. Legacy (unstamped) agents stay
    visible, the single-owner-legacy rule. An id with mailbox
    files but no registry record is unknown, not readable."""
    record = hive.get_agent(agent_id)
    if record is None or not record.visible_to(user.id):
        raise HTTPException(404, f"unknown agent: {agent_id}")
    return record


@router.get("/teams/hive/agents")
async def hive_agents(user: Any = Depends(get_current_user)):
    hive = _hive()
    return {"agents": [_dump(a) for a in hive.load_registry().values()
                       if a.visible_to(user.id)]}


@router.post("/teams/hive/agents", status_code=201)
async def hive_create_agent(payload: HiveAgentIn, user: Any = Depends(get_current_user)):
    hive = _hive()
    try:
        return _dump(hive.create_agent(payload.agent_id, payload.role, cwd=payload.cwd,
                                       session=payload.session, identity=payload.identity,
                                       owner_id=user.id))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/teams/hive/agents/{agent_id}/archive")
async def hive_archive_agent(agent_id: str, user: Any = Depends(get_current_user)):
    hive = _hive()
    _hive_visible_agent(hive, agent_id, user)
    try:
        return _dump(hive.archive_agent(agent_id))
    except (ValueError, KeyError) as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/teams/hive/messages", status_code=201)
async def hive_send_message(payload: HiveMessageIn, user: Any = Depends(get_current_user)):
    hive = _hive()
    # FIX19-BACKEND: no writing into another account's agent
    # outbox, and no injecting mail into its inbox. Unknown/legacy
    # senders keep the recorded-and-bounced behaviour.
    for agent_id in (payload.sender, payload.recipient):
        record = hive.get_agent(agent_id)
        if record is not None and not record.visible_to(user.id):
            raise HTTPException(404, f"unknown agent: {agent_id}")
    try:
        return _dump(hive.send_message(payload.sender, payload.recipient, payload.subject, payload.body,
                                       reply_expected=payload.reply_expected, broadcast=payload.broadcast))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/teams/hive/agents/{agent_id}/inbox")
async def hive_inbox(agent_id: str, user: Any = Depends(get_current_user)):
    hive = _hive()
    _hive_visible_agent(hive, agent_id, user)
    try:
        return {"messages": [_dump(m) for m in hive.inbox_messages(agent_id)]}
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/teams/hive/agents/{agent_id}/outbox")
async def hive_outbox(agent_id: str, user: Any = Depends(get_current_user)):
    hive = _hive()
    _hive_visible_agent(hive, agent_id, user)
    try:
        return {"messages": [_dump(m) for m in hive.outbox_messages(agent_id)]}
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/teams/hive/route")
async def hive_route(user: Any = Depends(get_current_user)):
    return _hive().route_messages(owner_id=user.id)


@router.post("/teams/hive/closing")
async def hive_closing(user: Any = Depends(get_current_user)):
    return _dump(_hive().closing_time_broadcast(owner_id=user.id))


@router.get("/teams/hive/closing/acks")
async def hive_acks(user: Any = Depends(get_current_user)):
    return _hive().collect_acks(owner_id=user.id)


class BreakerBeatIn(BaseModel):
    unhealthy: bool
    reason: str = ""


@router.post("/teams/hive/breaker/beat")
async def hive_breaker_beat(payload: BreakerBeatIn, user: Any = Depends(get_current_user)):
    # Server-side tick: state persists in hive/breaker.json, never a browser timer.
    return _breaker_level(payload.unhealthy, payload.reason)


# ---------------------------------------------------------------- hook queue + phone approval
class HookDecideIn(BaseModel):
    approval_id: str
    decision: str


@router.get("/teams/hooks/queue")
async def hook_queue_list(user: Any = Depends(get_current_user)):
    queue = _queue()
    return {"pending": [_dump(q) for q in queue.pending()], "head": _dump(queue.head())}


@router.post("/teams/hooks/queue/decide")
async def hook_queue_decide(payload: HookDecideIn, user: Any = Depends(get_current_user)):
    result = _queue().decide(payload.approval_id, payload.decision)
    if not result.get("ok"):
        err = result.get("error", "Decision failed.")
        raise HTTPException(404 if "stale" in err or "empty" in err else 400, err)
    return result


class PhoneIssueIn(BaseModel):
    approval_id: str
    tool: str
    command_preview: str
    session_id: str = ""


@router.post("/teams/hooks/phone/issue")
async def phone_issue(payload: PhoneIssueIn, user: Any = Depends(get_current_user)):
    # The raw token is returned exactly once; only its hash is stored.
    return _phone_store().issue(payload.approval_id, payload.tool, payload.command_preview, payload.session_id)


class PhoneConsumeIn(BaseModel):
    token: str
    approval_id: str
    tool: str
    command_preview: str
    decision: str
    session_id: str = ""


@router.post("/teams/hooks/phone/consume")
async def phone_consume(payload: PhoneConsumeIn, user: Any = Depends(get_current_user)):
    consumed = _phone_store().consume(payload.token, payload.approval_id, payload.tool,
                                      payload.command_preview, payload.decision, payload.session_id)
    if not consumed.get("ok"):
        raise HTTPException(400, consumed.get("error", "Token consume failed."))
    # Apply through the normal queue path so the head (stale-click) guard still applies.
    # OPT-5 (D-OPT5-3): consume runs first so the token's fingerprint
    # check authorises the exact request before any side effect — but a
    # failed decide must not burn the token, so release it for retry.
    decided = _queue().decide(payload.approval_id, payload.decision)
    if not decided.get("ok"):
        _phone_store().release(payload.token)
        raise HTTPException(400, decided.get("error", "Queue decision failed."))
    return {"ok": True, "token": consumed, "queue": decided}


# ---------------------------------------------------------------- worktrees
class WorktreeCreateIn(BaseModel):
    repo: str
    name: str


class WorktreeRemoveIn(BaseModel):
    repo: str
    name: str


class WorktreeRunIn(BaseModel):
    path: str
    command: list[str]
    timeout: float = 120.0


class WorktreeAnnotateIn(BaseModel):
    diff_text: str
    comments: list[dict[str, Any]]


@router.get("/teams/worktrees")
async def worktree_list(repo: str, user: Any = Depends(get_current_user)):
    from ..worktrees import WorktreeError, list_worktrees

    # FIX6-BB BB6-1: a non-repo folder raised WorktreeError past the
    # route (500); the sibling worktree routes already map it to 422.
    try:
        return {"worktrees": [_dump(w) for w in list_worktrees(_contained(repo))]}
    except (WorktreeError, ValueError) as exc:
        raise HTTPException(
            422, "That folder is not a git repository Sangam can list worktrees for."
        ) from exc


@router.post("/teams/worktrees", status_code=201)
async def worktree_create(payload: WorktreeCreateIn, user: Any = Depends(get_current_user)):
    from ..worktrees import WorktreeError, create_worktree

    try:
        parent = _workspace_root() / "worktrees"
        return _dump(create_worktree(_contained(payload.repo), parent, payload.name))
    except (WorktreeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/teams/worktrees/remove")
async def worktree_remove(payload: WorktreeRemoveIn, user: Any = Depends(get_current_user)):
    from ..worktrees import WorktreeError, remove_worktree

    try:
        parent = _workspace_root() / "worktrees"
        remove_worktree(_contained(payload.repo), parent, payload.name)
        return {"ok": True, "name": payload.name}
    except (WorktreeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/teams/worktrees/run")
async def worktree_run(payload: WorktreeRunIn, user: Any = Depends(get_current_user)):
    from ..worktrees import WorktreeError, run_in_worktree

    try:
        return run_in_worktree(_contained(payload.path), payload.command, timeout=payload.timeout)
    except (WorktreeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/teams/worktrees/annotate")
async def worktree_annotate(payload: WorktreeAnnotateIn, user: Any = Depends(get_current_user)):
    from ..worktrees import ReviewComment, annotate_diff

    try:
        comments = [ReviewComment(**c) for c in payload.comments]
        return annotate_diff(payload.diff_text, comments)
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


# ---------------------------------------------------------------- skills: creator / import / personas
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _draft_dir(name: str) -> Path:
    if not _NAME_RE.match(name or ""):
        raise HTTPException(422, "Skill name must be alphanumeric, dash, or underscore.")
    return _workspace_root() / "skill-drafts" / name


class CreatorDraftIn(BaseModel):
    name: str
    description: str
    body: str = ""
    # P16-REF: paste a program's --help output and Sangam drafts the
    # skill body from it (draft only; publish gate unchanged).
    cli_help: str = ""
    program: str = ""
    category: str = "misc"
    invocation: str = "both"
    model_invocation: StrictBool = True  # FIX50-B
    tags: list[str] = Field(default_factory=list)
    triggers: list[str] = Field(default_factory=list)


@router.post("/skills/creator/draft", status_code=201)
async def creator_draft(payload: CreatorDraftIn, user: Any = Depends(get_current_user)):
    from ..skills.creator import draft_skill

    body = payload.body
    if payload.cli_help.strip():
        from ..skills.cli_draft import body_from_cli_help  # noqa: PLC0415

        body = body_from_cli_help(payload.program.strip() or payload.name,
                                  payload.cli_help)
    if not body.strip():
        raise HTTPException(422, "Give the skill a body, or paste a program's help text.")
    path = await asyncio.to_thread(
        draft_skill, _draft_dir(payload.name), payload.name,
        payload.description, body, category=payload.category,
        invocation=payload.invocation,
        model_invocation=payload.model_invocation, tags=payload.tags,
        triggers=payload.triggers)
    return {"name": payload.name, "dir": str(path)}


class CreatorEvaluateIn(BaseModel):
    name: str
    test_prompts: list[dict[str, Any]]


@router.post("/skills/creator/evaluate")
async def creator_evaluate(payload: CreatorEvaluateIn, user: Any = Depends(get_current_user)):
    from ..skills.creator import evaluate_skill

    try:
        return await asyncio.to_thread(
            evaluate_skill, _draft_dir(payload.name), payload.test_prompts)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class CreatorPublishIn(BaseModel):
    name: str
    eval_report: dict[str, Any]


@router.post("/skills/creator/publish")
async def creator_publish(payload: CreatorPublishIn, user: Any = Depends(get_current_user)):
    from ..skills.creator import publish_skill

    try:
        return await asyncio.to_thread(
            publish_skill, _draft_dir(payload.name), payload.eval_report)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class ImportPreviewIn(BaseModel):
    owner: str
    repo: str
    skill: str
    ref: str = "main"


def _curated_preview_digest(preview: dict) -> str:
    from ..preview_tokens import digest_of

    return digest_of({
        k: preview.get(k) for k in
        ("owner", "repo", "skill", "ref", "commit", "files",
         "destination")})


@router.post("/skills/import/preview")
async def import_preview(payload: ImportPreviewIn, request: Request,
                         user: Any = Depends(get_current_user)):
    # SB-07 session-only + signed preview (see import_install).
    from ..preview_tokens import mint_preview_token, require_session
    from ..skills.importer import preview_curated_import

    require_session(request)
    try:
        preview = await asyncio.to_thread(
            preview_curated_import, payload.owner, payload.repo,
            payload.skill, payload.ref)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"Upstream fetch failed: {exc}") from exc
    preview["preview_token"] = mint_preview_token(
        kind="skill-import", user_id=user.id,
        digest=_curated_preview_digest(preview))
    return preview


class ImportInstallIn(BaseModel):
    preview: dict[str, Any]
    preview_token: str = Field(default="", max_length=4000)


@router.post("/skills/import/install")
async def import_install(payload: ImportInstallIn, request: Request,
                         user: Any = Depends(get_current_user)):
    # SB-07: the submitted preview is client-echoed and therefore
    # untrusted on its own — install only under the signed,
    # single-use token minted when this account previewed exactly
    # this manifest, from a signed-in session.
    from ..preview_tokens import redeem_preview_token, require_session
    from ..skills.importer import install_curated

    require_session(request)
    if not redeem_preview_token(
            payload.preview_token, kind="skill-import",
            user_id=user.id,
            digest=_curated_preview_digest(payload.preview)):
        raise HTTPException(
            422, "Preview this skill first — the preview expired or "
                 "does not match what would be installed.")
    try:
        return await asyncio.to_thread(install_curated, payload.preview)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"Upstream fetch failed: {exc}") from exc


@router.get("/skills/personas")
async def personas_list(user: Any = Depends(get_current_user)):
    from ..persona_registry import load_personas

    out = []
    for p in load_personas().values():
        d = _dump(p)
        d.pop("body", None)
        out.append(d)
    return {"personas": out}


@router.get("/skills/personas/suggest")
async def personas_suggest(task: str, user: Any = Depends(get_current_user)):
    from ..persona_registry import suggest_personas

    return {"suggestions": [_dump(p) for p in suggest_personas(task)]}


@router.get("/skills/personas/validate")
async def personas_validate(user: Any = Depends(get_current_user)):
    from ..persona_registry import validate_roster

    return validate_roster()


# ---------------------------------------------------------------- lessons
class LessonFromOutlineIn(BaseModel):
    topic: str
    outline: list[dict[str, Any]]


@router.post("/lessons/from-outline")
async def lesson_from_outline(payload: LessonFromOutlineIn, user: Any = Depends(get_current_user)):
    from ..lesson_player import lesson_from_outline

    try:
        return lesson_from_outline(payload.topic, payload.outline)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@dataclasses.dataclass
class _LessonPlayerEntry:
    owner_id: str
    player: Any
    expires_at: float | None = None


_LESSON_PLAYERS: dict[str, _LessonPlayerEntry] = {}
_TRANSIENT_PLAYER_TTL = 15 * 60
# FIX14-SPEED: non-transient players never expire; without a cap
# every create held its scenes for the process lifetime.
_MAX_LESSON_PLAYERS = 256

logger = logging.getLogger(__name__)

# Lesson-player TTS wiring: voice.synthesize() returns raw bytes while
# LessonPlayer.play_step() returns an audio REF, so narration is
# stored via the media-file precedent (save_media_file + GET
# /media/{id}) rather than a third serving mechanism. A TTS failure
# returns None — the lesson continues on text, never breaks, and
# never fabricates audio.
_TTS_MIME_EXT = {
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/wave": "wav",
    "audio/mpeg": "mp3", "audio/mp3": "mp3",
    "audio/ogg": "ogg", "audio/webm": "webm", "audio/mp4": "m4a",
}


def _lesson_narrate(player_id: str, text: str, owner_id: str) -> dict | None:
    """Speech text -> stored-audio ref {media_id, url, mime_type} or None.

    Backed by the already-configured voice engine; no new engine,
    no new dependency. Any failure (no engine, empty text, engine
    error, empty bytes) degrades to None so the lesson plays on.
    """
    if not is_enabled("voice"):
        return None

    from ..voice import service as voice_service
    from .media_routes import save_media_file

    try:
        audio_bytes, mime = voice_service.synthesize(text)
        ext = _TTS_MIME_EXT.get(mime, "wav")
        att = save_media_file(audio_bytes, f"lesson-{player_id}.{ext}", mime, owner_id=owner_id)
    except Exception as exc:  # noqa: BLE001 - fail soft by design
        logger.warning("Lesson %s TTS failed, continuing on text: %s", player_id, exc)
        return None
    return {"media_id": att.id, "url": att.url, "mime_type": att.mime_type}


class LessonPlayerCreateIn(BaseModel):
    scenes: list[dict[str, Any]]
    transient: bool = False


@router.post("/lessons/player", status_code=201)
async def lesson_player_create(payload: LessonPlayerCreateIn, user: Any = Depends(get_current_user)):
    from ..lesson_player import LessonPlayer, LessonScene

    pid = f"les-{uuid.uuid4().hex[:12]}"
    owner_id = user.id
    try:
        player = LessonPlayer([LessonScene.from_dict(s) for s in payload.scenes])
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    expires_at = None
    now = monotonic()
    # FIX14-SPEED: sweep expired transient players on every create
    # (was only when the new player itself was transient), then cap
    # the registry oldest-first.
    expired = [key for key, entry in _LESSON_PLAYERS.items()
               if entry.expires_at is not None and entry.expires_at <= now]
    for key in expired:
        del _LESSON_PLAYERS[key]
    if payload.transient:
        expires_at = now + _TRANSIENT_PLAYER_TTL
    _LESSON_PLAYERS[pid] = _LessonPlayerEntry(owner_id, player, expires_at)
    while len(_LESSON_PLAYERS) > _MAX_LESSON_PLAYERS:
        _LESSON_PLAYERS.pop(next(iter(_LESSON_PLAYERS)))
    return {"player_id": pid, "snapshot": player.snapshot()}


def _lesson_player_entry(pid: str, owner_id: str) -> _LessonPlayerEntry:
    entry = _LESSON_PLAYERS.get(pid)
    if entry is None or entry.owner_id != owner_id:
        raise HTTPException(404, "Unknown lesson player.")
    if entry.expires_at is not None and entry.expires_at <= monotonic():
        del _LESSON_PLAYERS[pid]
        raise HTTPException(404, "Unknown lesson player.")
    return entry


def _player(pid: str, owner_id: str):
    return _lesson_player_entry(pid, owner_id).player


@router.get("/lessons/player/{player_id}")
async def lesson_player_get(player_id: str, user: Any = Depends(get_current_user)):
    return {"player_id": player_id, "snapshot": _player(player_id, user.id).snapshot()}


@router.post("/lessons/player/{player_id}/start")
async def lesson_player_start(player_id: str, user: Any = Depends(get_current_user)):
    return _player(player_id, user.id).start()


@router.post("/lessons/player/{player_id}/pause")
async def lesson_player_pause(player_id: str, user: Any = Depends(get_current_user)):
    return _player(player_id, user.id).pause()


@router.post("/lessons/player/{player_id}/resume")
async def lesson_player_resume(player_id: str, user: Any = Depends(get_current_user)):
    return _player(player_id, user.id).resume()


@router.post("/lessons/player/{player_id}/play-step")
async def lesson_player_step(player_id: str, user: Any = Depends(get_current_user)):
    entry = _lesson_player_entry(player_id, user.id)
    try:
        step = entry.player.play_step()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if entry.expires_at is not None and step.get("finished"):
        del _LESSON_PLAYERS[player_id]
    if step.get("action") == "speech":
        step["audio"] = await run_in_threadpool(_lesson_narrate, player_id, step["text"], user.id)
    return step


class LessonInterruptIn(BaseModel):
    question: str


@router.post("/lessons/player/{player_id}/interrupt")
async def lesson_player_interrupt(player_id: str, payload: LessonInterruptIn, user: Any = Depends(get_current_user)):
    return _player(player_id, user.id).interrupt(payload.question)


@router.post("/lessons/player/{player_id}/end-discussion")
async def lesson_player_end_discussion(player_id: str, user: Any = Depends(get_current_user)):
    return _player(player_id, user.id).end_discussion()


class LessonAnswerIn(BaseModel):
    answer: str


@router.post("/lessons/player/{player_id}/answer")
async def lesson_player_answer(player_id: str, payload: LessonAnswerIn, user: Any = Depends(get_current_user)):
    return _player(player_id, user.id).answer_question(payload.answer)
