"""single_call_once.py — exactly-once for single-call spend paths (P38).

The P37 leftover family: fit benchmark/batch/subscription-ask,
distribution eval-loop run + public embed chat, code-graph tour
notes/domain labels, image-prompt/describe/caption and knowledge
grounded-answer/LLM-grade/extract-save each spent a model call (or
saved a duplicate row) with no client idempotency key and no global
budget reservation, so a double-click, a lost response or a restored
draft spent again and a hard-stopped account could still spend
through them.

One shared helper instead of a sixth copy of the learn/compare/eval
claim block: reserve the worst case against the global budget first
(a refusal, incl. a hand-edited corrupt cap, burns no intent), then
claim the client intent (reusing P32 ``run_idempotency_claims`` — no
new table/routes/tools/settings, no Alembic migration); the twin
that loses the claim settles its own reservation at zero and replays
the winner's stored result, secret-scrubbed, with plain
deduplicated words. A still-running twin answers a plain 409, a
recorded failure a scrubbed 502, and a claim that cannot be decided
fails closed (503, nothing starts). Pre-effect refusals raised as
``PreEffectRefusal`` (or checked by the caller before calling) burn
no intent, so fixing the cause and retrying runs for real.

Usage is not reported by these completers, so reservations settle
at zero (compare/eval/learn precedent) — the gate bounds the start;
no spend numbers are invented. The durable run record's title is
generic: the user's words never ride into the record.

Stored results are scrubbed BEFORE chunking (a labelled secret
split across a chunk boundary would otherwise reassemble on
replay) and gzip-packed when that is what fits the run record's
50k steps cap (tour/batch/eval results are larger than a lesson);
a result too large even packed replays as the caller's summary
with the truncation stated, never a corrupt half-result.
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import json
import threading
import uuid

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

# P38 seam: run_guardrails stays deferred (P38-PERF split). This
# module is imported by fit_routes, which co-loads with models on
# core /api/models traffic, so a top-level guardrails import would
# pull the 85 KB module into first paint. Import it at call time
# instead — only the spend paths below (and key validation) need it.
# P46 seam: run_history stays deferred too. projects_routes (eager
# shared, core /api/projects traffic) now imports this module for
# KeyedIn/run_create_once, so a top-level run_history import would
# pull the heavy module into first paint (P41 deferral pin). The
# spend/record paths import it at call time, like run_guardrails.

_STORED_CHUNK = 1800
# The run record caps steps_json at 50,000 chars; leave room for the
# step wrappers around the chunks.
_STORED_CAP = 44_000


class CrossLoopLock:
    """Async lock that also works when callers run on different
    event loops (P44-AUTO-AGENT).

    A plain ``asyncio.Lock`` waiter parks on its own loop; under
    threaded test clients (and any multi-loop embedding) the
    holder's release can wake a future on a loop that is not
    running it, deadlocking the critical section. Acquiring a
    threading lock in a worker thread parks only that thread —
    every loop stays free to run the holder. Uncontended acquire
    is one thread hop on low-volume mutation paths.
    """

    def __init__(self):
        self._lock = threading.Lock()

    async def __aenter__(self):
        await asyncio.to_thread(self._lock.acquire)
        return self

    async def __aexit__(self, *exc):
        self._lock.release()
        return False


class KeyedIn(BaseModel):
    """One idempotency key per user intent; a replay returns the
    original result instead of spending again (P37 shape)."""

    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        from .run_guardrails import (  # noqa: PLC0415 — deferred, see top
            clean_client_idempotency_key,
        )

        return clean_client_idempotency_key(value)


def _invalid_model_detail(model_id: str | None) -> str:
    shown = f" ({model_id})" if model_id else ""
    return (f"That model is not available{shown}. "
            "Pick a model in Settings and try again.")


def _is_invalid_model(exc: BaseException) -> bool:
    # Deferred: llm pulls the provider graph (module docstring).
    from .llm import InvalidModelIdError  # noqa: PLC0415

    return isinstance(exc, InvalidModelIdError)


class PreEffectRefusal(Exception):
    """A refusal before any spend/effect: the intent is released,
    not burned, so fixing the cause and retrying runs for real."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


_LOCAL_PROVIDERS = frozenset({
    "ollama", "mock", "gateway", "lmstudio", "llamacpp", "local",
})


def model_is_local_or_free(model_id: str | None) -> bool:
    """P42-AUTO-AGENT: a local/free model bills nobody, so it is
    never cap-refused (the no-money user must always be able to
    fall back to it — budgets.py P38/P40 rule, extended to the
    run-budget reservation, whose token axis otherwise refused a
    local model under a crossed/corrupt cap). Locality is the
    provider prefix (``ollama::…`` / ``ollama/…``); free is a
    known-zero price in the bundled table. An unknown price is
    NOT free — it still reserves on the token axis."""
    if not model_id or not isinstance(model_id, str):
        return False
    provider = model_id.split("::", 1)[0] if "::" in model_id else \
        model_id.split("/", 1)[0]
    if provider.strip().lower() in _LOCAL_PROVIDERS:
        return True
    try:
        from .providers.pricing import model_prices  # noqa: PLC0415

        litellm_id = model_id.split("::", 1)[1] \
            if "::" in model_id else model_id
        prices = model_prices(litellm_id)
    except Exception:  # noqa: BLE001 — pricing is best-effort
        return False
    return prices is not None and prices[0] == 0 and prices[1] == 0


def scrubbed(out: dict) -> dict:
    """Model output secret-scrubbed before it is returned or stored.

    Scrub the parsed structure, never the JSON text: the labelled-
    secret pattern would eat a closing quote and corrupt it (P37).
    """
    from .run_history import scrub_replay_value  # noqa: PLC0415

    value = scrub_replay_value(out)
    return value if isinstance(value, dict) else out


def _stored_steps(tool: str, payload: dict, summary) -> list[dict]:
    text = json.dumps(scrubbed(payload), default=str)
    if len(text) > _STORED_CAP:
        packed = "gz:" + base64.b64encode(
            gzip.compress(text.encode(), mtime=0)).decode()
        if len(packed) <= _STORED_CAP:
            text = packed
        else:
            summary = summary(payload) if summary else {}
            text = json.dumps(
                {**scrubbed(summary or {}),
                 "_replay_summary_only": True}, default=str)
    from .run_history import append_step  # noqa: PLC0415

    steps: list[dict] = []
    for start in range(0, len(text), _STORED_CHUNK):
        append_step(steps, {"kind": "tool_result", "tool": tool,
                            "content": text[start:start + _STORED_CHUNK]})
    return steps


async def _replay(user_id: str, claim: dict, tool: str, label: str):
    """Answer a replayed intent from the original record."""
    from .run_history import (  # noqa: PLC0415
        load_replay_run,
        scrub_replay_value,
    )

    run = await load_replay_run(user_id, claim.get("resource_id"))
    chunks = [s.get("content") or "" for s in (run or {}).get("steps", [])
              if s.get("tool") == tool]
    if chunks:
        text = "".join(chunks)
        try:
            if text.startswith("gz:"):
                text = gzip.decompress(
                    base64.b64decode(text[3:])).decode()
            stored = json.loads(text)
        except (ValueError, TypeError, OSError):
            stored = None
        if isinstance(stored, dict):
            summary_only = bool(stored.pop("_replay_summary_only", False))
            detail = (f"This {label} already ran, so it was not run "
                      "again. Showing the original.")
            if summary_only:
                detail = (f"This {label} already ran, so it was not "
                          "run again. Its full result was too large "
                          "to show again; showing its summary.")
            return {**stored, "deduplicated": True,
                    "record_id": claim.get("resource_id"),
                    "detail": detail}
    status = (run or {}).get("status") or claim.get("outcome") or (
        "error" if claim.get("status") == "failed" else "running")
    if status == "running":
        return JSONResponse(status_code=409, content={
            "deduplicated": True, "status": "running",
            "record_id": claim.get("resource_id"),
            "detail": f"This {label} already started, so it was not "
                      "started again. Try again in a moment to see "
                      "its result."})
    return JSONResponse(status_code=502, content={
        "deduplicated": True, "status": status,
        "record_id": claim.get("resource_id"),
        "detail": scrub_replay_value(
            ((run or {}).get("error") or claim.get("detail") or "")
            + f" This {label} already ran and did not finish, so it "
              "was not run again.")})


async def run_single_call_once(  # noqa: PLR0912, PLR0913, PLR0915 — claim + replay + guard in one helper, all inputs named
        user_id: str, *, scope: str, label: str, kind: str,
        key: str | None, produce, text: str = "",
        model_id: str | None = None, calls: int = 1,
        output_tokens: int = 1500, guard=None, summary=None):
    """Run one single-call spend/effect exactly once.

    ``produce`` is an async callable returning the result dict.
    ``guard`` (optional) runs after the claim, before any spend, and
    may raise ``PreEffectRefusal`` (intent released) — the embed
    daily-cap reservation rides it. ``model_id=None`` means no
    model spend to gate (local op, subscription quota, extract
    save): the claim still applies, no reservation is taken.
    """
    from .run_history import (  # noqa: PLC0415 — deferred, see top
        RunOutcome,
        begin_run,
        close_run,
        scrub_replay_value,
    )
    from .run_history import (  # noqa: PLC0415 — deferred, see top
        RunOutcome,
        begin_run,
        close_run,
        scrub_replay_value,
    )
    from .run_guardrails import (  # noqa: PLC0415 — deferred, see top
        claim_run_idempotency,
        complete_run_idempotency,
        release_run_idempotency,
        reserve_budget,
        settle_budget_reservations,
        worst_case_estimate,
    )

    reservation_ids: tuple = ()
    if model_id is not None and not model_is_local_or_free(model_id):
        estimate = worst_case_estimate(
            text, steps=max(1, calls), model_id=model_id,
            output_tokens_per_step=max(1, output_tokens))
        verdict = await reserve_budget(
            user_id, "global", None,
            estimated_tokens=estimate["estimated_tokens"],
            estimated_cost_usd=estimate["estimated_cost_usd"])
        if not verdict.allowed:
            raise HTTPException(status_code=429, detail=verdict.reason)
        reservation_ids = tuple(verdict.reservation_ids)
    minted_run_id = f"run-{uuid.uuid4().hex[:12]}"
    try:
        claim, is_new = await claim_run_idempotency(
            user_id, scope, key, resource_id=minted_run_id)
    except RuntimeError as exc:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    tool = f"{scope}-result"
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        return await _replay(user_id, claim, tool, label)
    claim_id = claim["id"] if claim else None
    release_guard = None
    try:
        if guard is not None:
            release_guard = await guard()
    except PreEffectRefusal as exc:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise HTTPException(status_code=exc.status_code,
                            detail=exc.detail) from exc
    except Exception:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise
    # Generic title: the user's words may carry a labelled secret —
    # they never ride into the durable record.
    await begin_run(user_id=user_id, kind=kind,
                    title=f"{kind} — {label}", model=None,
                    run_id=minted_run_id)
    status, error, out = "done", None, None
    recorded = False
    try:
        out = scrubbed(await produce())
    except PreEffectRefusal as exc:
        # No spend/effect happened: release the intent, record the
        # refusal so the run record stays truthful.
        recorded = True
        await close_run(minted_run_id, user_id,
                        RunOutcome(status="error", error=exc.detail), {})
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise HTTPException(status_code=exc.status_code,
                            detail=exc.detail) from exc
    except HTTPException as exc:
        status, error = "error", scrub_replay_value(str(exc.detail))
        raise
    except Exception as exc:  # noqa: BLE001 — recorded, then plain
        from .contracts import redact_error_message  # noqa: PLC0415

        if _is_invalid_model(exc):
            # FIX18-BACKEND: an unusable model id is client input,
            # not a provider outage (FIX17 learn precedent) — plain
            # 422, and the intent is released like a pre-effect
            # refusal so fixing the model and retrying the same key
            # runs for real instead of replaying a stored 502.
            recorded = True
            detail = _invalid_model_detail(model_id)
            await close_run(minted_run_id, user_id,
                            RunOutcome(status="error", error=detail), {})
            await settle_budget_reservations(reservation_ids, 0, 0.0)
            await release_run_idempotency(claim_id)
            raise HTTPException(status_code=422, detail=detail) from exc
        status, error = "error", scrub_replay_value(
            redact_error_message(str(exc)))
        raise HTTPException(status_code=502, detail=error) from exc
    finally:
        if release_guard is not None:
            await release_guard()
        if not recorded:
            await close_run(
                minted_run_id, user_id,
                RunOutcome(status=status, error=error,
                           steps=_stored_steps(tool, out, summary)
                           if out is not None else []), {})
            await settle_budget_reservations(reservation_ids, 0, 0.0)
            await complete_run_idempotency(
                claim_id, "done" if status == "done" else "failed",
                resource_id=minted_run_id, outcome=status,
                detail=error or "")
    return {**out, "deduplicated": False, "record_id": minted_run_id}


def rollback_on_error(db, produce):
    """P46-AUTO-AGENT: wrap a produce that may hold a write lock
    (e.g. lock_owned_project's UPDATE) when it refuses. Without
    the rollback the request transaction keeps SQLite's write
    lock while the helper records the refusal / releases the
    claim on another session — that write blocks until the busy
    timeout and the claim stays ``running``, so every same-key
    retry answers 409 forever. Success paths commit inside
    produce and are untouched."""
    async def _wrapped():
        try:
            return await produce()
        except BaseException:
            await db.rollback()
            raise

    return _wrapped


async def run_create_once(  # noqa: PLR0913 — all inputs named, helper precedent
        user_id: str, *, scope: str, label: str,
                          kind: str, key: str | None, produce,
                          shown_once: dict | None = None,
                          headers: dict | None = None,
                          status_code: int = 201,
                          text: str = "",
                          model_id: str | None = None,
                          calls: int = 1,
                          output_tokens: int = 1500):
    """Exactly-once create (P40): duplicate-row sibling of the spend
    paths. ``produce`` returns the stored-safe result; secrets that
    are shown once (page/embed/webhook tokens) ride ``shown_once``,
    a dict ``produce`` fills — they are merged into the winner's
    answer only and never stored, so a replay cannot re-show them
    (the plain deduplicated detail says it already ran). Unkeyed
    callers keep the legacy behaviour exactly. A replay answers 200
    with ``deduplicated: true``; the winner keeps ``status_code``.

    P41: ``model_id`` turns this into a spend path too — the worst
    case is reserved against the global budget BEFORE the claim (a
    refusal, incl. a corrupt cap, burns no intent), and unkeyed
    callers are budget-gated as well (only the claim is keyed), so
    a hard-stopped account cannot spend by omitting the key. Exact
    user text may ride ``shown_once``: the winner sees it verbatim,
    the stored replay stays secret-scrubbed.
    """
    if not key:
        reservation_ids: tuple = ()
        if model_id is not None and not model_is_local_or_free(model_id):
            from .run_guardrails import (  # noqa: PLC0415 — deferred
                reserve_budget,
                settle_budget_reservations,
                worst_case_estimate,
            )

            estimate = worst_case_estimate(
                text, steps=max(1, calls), model_id=model_id,
                output_tokens_per_step=max(1, output_tokens))
            verdict = await reserve_budget(
                user_id, "global", None,
                estimated_tokens=estimate["estimated_tokens"],
                estimated_cost_usd=estimate["estimated_cost_usd"])
            if not verdict.allowed:
                raise HTTPException(status_code=429,
                                    detail=verdict.reason)
            reservation_ids = tuple(verdict.reservation_ids)
            try:
                out = await produce()
            except PreEffectRefusal as exc:
                raise HTTPException(status_code=exc.status_code,
                                    detail=exc.detail) from exc
            except Exception as exc:
                if _is_invalid_model(exc):  # FIX18: plain 422, not 500/502
                    raise HTTPException(
                        status_code=422,
                        detail=_invalid_model_detail(model_id)) from exc
                raise
            finally:
                await settle_budget_reservations(reservation_ids, 0, 0.0)
            return JSONResponse({**out, **(shown_once or {})},
                                status_code=status_code, headers=headers)
        try:
            out = await produce()
        except PreEffectRefusal as exc:
            raise HTTPException(status_code=exc.status_code,
                                detail=exc.detail) from exc
        except Exception as exc:
            if _is_invalid_model(exc):  # FIX18: plain 422, not 500/502
                raise HTTPException(
                    status_code=422,
                    detail=_invalid_model_detail(model_id)) from exc
            raise
        return JSONResponse({**out, **(shown_once or {})},
                            status_code=status_code, headers=headers)
    result = await run_single_call_once(
        user_id, scope=scope, label=label, kind=kind, key=key,
        produce=produce, text=text, model_id=model_id, calls=calls,
        output_tokens=output_tokens)
    if isinstance(result, JSONResponse):
        return result
    if not result.get("deduplicated"):
        result = {**result, **(shown_once or {})}
        return JSONResponse(result, status_code=status_code,
                            headers=headers)
    return JSONResponse(result, status_code=200, headers=headers)
