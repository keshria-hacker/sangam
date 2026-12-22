"""
api_routes/teams_routes.py — multi-agent team API.

Gated end-to-end by FEATURE_MULTI_AGENT. Team runs are synchronous
(non-streaming) JSON: specialists fan out concurrently, the coordinator
synthesizes, and the full result (including per-specialist outputs) is
returned for the UI to render.

P33-AUTO-AGENT: team run/stream/retry previously spent the model
with no budget gate and no client idempotency key — a hard-stopped
account could still spend via a team, and a double-click or
lost-response retry ran (and spent) twice. All three now claim
the intent first (replay returns the original recorded run),
reserve the worst case against the global budget before any
model call, and record the run in the durable history
(kind="team") so the replay has stored steps to return. Team
usage is not reported back by the engine, so the reservation
settles at zero (release) like crew decomposition — the gate
bounds the start; it does not invent spend numbers.
"""
from __future__ import annotations

import uuid
from contextlib import aclosing

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from ..auth import get_current_user
from ..database import get_db
from ..feature_flags import is_enabled
from ..run_guardrails import (
    claim_run_idempotency,
    clean_client_idempotency_key,
    complete_run_idempotency,
    release_run_idempotency,
    reserve_budget,
    settle_and_release_claim,
    settle_budget_reservations,
    worst_case_estimate,
)
from ..run_history import (
    RunOutcome,
    append_step,
    begin_run,
    close_run,
    load_replay_run,
)
from backend.run_history import plain_run_error, plain_stored_run_error

from ..teams import TeamError, list_teams, run_team
from .common import router


def _require_teams() -> None:
    if not is_enabled("multi_agent"):
        raise HTTPException(status_code=404, detail="Team runs are not turned on here.")


class TeamRunIn(BaseModel):
    team_id: str = Field(min_length=1, max_length=100)
    task: str = Field(min_length=1, max_length=8000)
    model: str | None = None
    # P33-AUTO-AGENT: one key per user intent; a replay returns
    # the original team run instead of running the team again.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


async def _claim_team(user_id: str, scope: str, key: str | None):
    """Claim one team intent; returns (minted_run_id, claim, is_new).

    A claim that cannot be decided fails closed (503).
    """
    minted_run_id = f"run-{uuid.uuid4().hex[:12]}"
    if not key:
        return minted_run_id, None, True
    try:
        claim, is_new = await claim_run_idempotency(
            user_id, scope, key, resource_id=minted_run_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return minted_run_id, claim, is_new


async def _reserve_team_budget(user_id: str, task: str, steps: int,
                               model_id: str, claim_id: str | None):
    """Reserve the worst case; a refusal releases the claim."""
    estimate = worst_case_estimate(task, steps=max(1, steps),
                                   model_id=model_id)
    verdict = await reserve_budget(
        user_id, "global", None,
        estimated_tokens=estimate["estimated_tokens"],
        estimated_cost_usd=estimate["estimated_cost_usd"])
    if not verdict.allowed:
        await release_run_idempotency(claim_id)
        raise HTTPException(status_code=429, detail=verdict.reason)
    return verdict.reservation_ids


def _team_steps(specialists: list[dict], synthesis: str) -> list[dict]:
    steps: list[dict] = []
    for spec in specialists:
        append_step(steps, {
            "kind": "tool_result", "tool": spec.get("agent_id") or "",
            "content": spec.get("output") or spec.get("error") or ""})
    if synthesis:
        append_step(steps, {"kind": "answer", "content": synthesis})
    return steps


async def _team_replay_dict(claim: dict, user_id: str,
                            team_id: str, task: str) -> dict:
    """Reconstruct the JSON team result from the recorded run."""
    run = await load_replay_run(user_id, claim.get("resource_id"))
    specialists, synthesis = [], ""
    for step in (run or {}).get("steps", []):
        if step.get("kind") == "tool_result":
            specialists.append({
                "agent_id": step.get("tool") or "", "role": "",
                "output": step.get("content") or "", "error": None,
                "elapsed_s": 0.0})
        elif step.get("kind") == "answer":
            synthesis = step.get("content") or ""
    status = (run or {}).get("status") or claim.get("outcome") or (
        "error" if claim.get("status") == "failed" else "running")
    return {
        "team_id": team_id, "task": task, "model": None,
        "provider": None, "synthesis": synthesis,
        "specialists": specialists, "elapsed_s": 0.0,
        "error": (run or {}).get("error") or None,
        "run_id": claim.get("resource_id"), "status": status,
        "deduplicated": True,
        "detail": ("This team run already started, so it was not "
                   "started again." if status == "running" else
                   "This team run already ran, so it was not run "
                   "again. Showing the original run."),
    }


@router.get("/teams")
async def get_teams():
    """List available agent teams."""
    _require_teams()
    return list_teams()


@router.post("/teams/run")
async def run_team_endpoint(
    payload: TeamRunIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Run a team on a task: fan-out to specialists, fan-in via coordinator."""
    _require_teams()
    from ..analytics import events as _ae
    from ..analytics import optional_user_id
    from ..analytics import record_event as _record
    from ..llm import default_model_id
    from ..teams.definitions import get_team

    model_id = payload.model or await default_model_id(db, user_id=user.id)
    if not model_id:
        raise HTTPException(status_code=400, detail=("No model available. Add a provider key or "
                            "start a local model, then try again."))
    team = get_team(payload.team_id)
    if team is None:
        raise HTTPException(status_code=404,
                            detail=plain_run_error("unknown team"))
    minted_run_id, claim, is_new = await _claim_team(
        user.id, f"team-run:{payload.team_id}", payload.idempotency_key)
    if not is_new:
        return await _team_replay_dict(claim, user.id,
                                       payload.team_id, payload.task)
    claim_id = claim["id"] if claim else None
    reservation_ids = await _reserve_team_budget(
        user.id, payload.task, len(team.specialists) + 1, model_id,
        claim_id)
    run_id = await begin_run(
        user_id=user.id, kind="team",
        title=f"{team.name} — {payload.task}", model=model_id,
        run_id=minted_run_id)
    status, error, steps = "done", None, []
    try:
        result = await run_team(payload.team_id, payload.task, model_id, db, user_id=user.id)
        steps = _team_steps(
            [{"agent_id": r.agent_id, "output": r.output,
              "error": r.error} for r in result.specialists],
            result.synthesis)
        if result.error and not result.synthesis:
            status, error = "error", result.error
    except TeamError as exc:
        status = "error"
        error = plain_stored_run_error(str(exc))
        raise HTTPException(status_code=400, detail=error) from exc
    except Exception as exc:  # noqa: BLE001 — plain refusal, raw logged
        status, error = "error", plain_run_error(exc)
        import logging as _logging  # noqa: PLC0415
        _logging.getLogger("sangam.teams_routes").warning(
            "team run failed", exc_info=True)
        raise HTTPException(status_code=502, detail=error) from exc
    finally:
        await close_run(run_id, user.id,
                        RunOutcome(status=status, error=error,
                                   steps=steps), {})
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await complete_run_idempotency(
            claim_id, "done" if status == "done" else "failed",
            resource_id=minted_run_id, outcome=status,
            detail=error or "")
    await _record(db, await optional_user_id(request, db), _ae.TEAM_RUN,
                  {"team_id": payload.team_id})
    if result.error and not result.synthesis:
        raise HTTPException(status_code=502,
                                detail=plain_stored_run_error(result.error))
    return {**result.to_dict(), "run_id": minted_run_id,
            "deduplicated": False}


@router.post("/teams/run/stream")
async def run_team_stream_endpoint(
    payload: TeamRunIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Stream a team run as SSE: per-specialist output + synthesis."""
    _require_teams()
    from fastapi.responses import StreamingResponse

    from ..llm import default_model_id
    from ..teams.definitions import get_team
    from ..teams.streaming import format_sse, stream_team_run

    model_id = payload.model or await default_model_id(db, user_id=user.id)
    if not model_id:
        raise HTTPException(status_code=400, detail=("No model available. Add a provider key or "
                            "start a local model, then try again."))
    team = get_team(payload.team_id)
    if team is None:
        raise HTTPException(status_code=404,
                            detail=plain_run_error("unknown team"))
    minted_run_id, claim, is_new = await _claim_team(
        user.id, f"team-stream:{payload.team_id}",
        payload.idempotency_key)
    if not is_new:
        replay = await _team_replay_dict(claim, user.id,
                                         payload.team_id, payload.task)

        async def _replay():
            yield format_sse({
                "type": "deduplicated", "deduplicated": True,
                "run_id": replay["run_id"], "status": replay["status"],
                "content": replay["detail"]})
            for spec in replay["specialists"]:
                yield format_sse({
                    "type": "specialist_start",
                    "agent_id": spec["agent_id"], "role": ""})
                yield format_sse({
                    "type": "specialist_done",
                    "agent_id": spec["agent_id"],
                    "output": spec["output"], "elapsed_s": 0.0})
            if replay["synthesis"]:
                yield format_sse({"type": "synthesis_start"})
                yield format_sse({"type": "synthesis_done",
                                  "output": replay["synthesis"]})
            if replay["error"] and not replay["synthesis"]:
                yield format_sse({"type": "error",
                                  "error": replay["error"]})
            yield format_sse({"type": "team_done", "elapsed_s": 0.0})

        return StreamingResponse(_replay(),
                                 media_type="text/event-stream")
    claim_id = claim["id"] if claim else None
    reservation_ids = await _reserve_team_budget(
        user.id, payload.task, len(team.specialists) + 1, model_id,
        claim_id)
    # The stream's run id doubles as the recorded run id, so
    # /teams/stop-agent and the Runs record name the same run.
    run_id = minted_run_id

    async def _gen():
        specialists: list[dict] = []
        synthesis = ""
        status, error = "done", None
        recorded_id = await begin_run(
            user_id=user.id, kind="team",
            title=f"{team.name} — {payload.task}", model=model_id,
            run_id=minted_run_id)
        try:
            async with aclosing(stream_team_run(
                payload.team_id, payload.task, model_id, db,
                run_id=run_id, user_id=user.id,
            )) as events:
                async for event in events:
                    if await request.is_disconnected():
                        status = "cancelled"
                        error = plain_run_error("client disconnected")
                        break
                    if event.get("type") == "specialist_done":
                        specialists.append({
                            "agent_id": event.get("agent_id"),
                            "output": event.get("output") or ""})
                    elif event.get("type") == "synthesis_done":
                        synthesis = event.get("output") or ""
                    elif event.get("type") == "error":
                        status, error = "error", event.get("error")
                    yield format_sse(event)
        except Exception as exc:  # noqa: BLE001 — plain error event, never truncated
            status, error = "error", plain_run_error(exc)
            import logging as _logging  # noqa: PLC0415
            _logging.getLogger("sangam.teams_routes").warning(
                "team stream failed", exc_info=True)
            yield format_sse({"type": "error", "error": error})
            yield format_sse({"type": "team_done", "elapsed_s": 0.0})
        finally:
            await close_run(
                recorded_id, user.id,
                RunOutcome(status=status, error=error,
                           steps=_team_steps(specialists, synthesis)),
                {})
            await settle_budget_reservations(reservation_ids, 0, 0.0)
            await complete_run_idempotency(
                claim_id, "done" if status == "done" else "failed",
                resource_id=minted_run_id, outcome=status,
                detail=error or "")

    return StreamingResponse(
        _gen(), media_type="text/event-stream",
        background=BackgroundTask(
            settle_and_release_claim, reservation_ids, claim_id))


class TeamStopIn(BaseModel):
    run_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)


@router.post("/teams/stop-agent")
async def stop_agent_endpoint(payload: TeamStopIn, user=Depends(get_current_user)):
    """Stop a single specialist mid-stream via task cancellation."""
    _require_teams()
    from ..teams.streaming import stop_specialist

    stopped = stop_specialist(payload.run_id, payload.agent_id, user_id=user.id)
    return {"run_id": payload.run_id, "agent_id": payload.agent_id, "stopped": stopped}


class TeamRetryIn(BaseModel):
    team_id: str = Field(min_length=1, max_length=100)
    task: str = Field(min_length=1, max_length=8000)
    agent_id: str = Field(min_length=1, max_length=100)
    model: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


@router.post("/teams/retry-agent")
async def retry_agent_endpoint(
    payload: TeamRetryIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Retry a single specialist agent."""
    _require_teams()
    from ..llm import default_model_id
    from ..teams.definitions import get_team
    from ..teams.runner import _run_specialist

    model_id = payload.model or await default_model_id(db, user_id=user.id)
    if not model_id:
        raise HTTPException(status_code=400, detail=("No model available. Add a provider key or "
                            "start a local model, then try again."))

    team = get_team(payload.team_id)
    if not team:
        raise HTTPException(status_code=404, detail=plain_run_error("unknown team"))

    spec = next((s for s in team.specialists if s.id == payload.agent_id), None)
    if not spec:
        raise HTTPException(status_code=404, detail=("That helper could not be found in this "
                        "team. Choose another helper and try again."))

    minted_run_id, claim, is_new = await _claim_team(
        user.id, f"team-retry:{payload.team_id}:{payload.agent_id}",
        payload.idempotency_key)
    if not is_new:
        replay = await _team_replay_dict(claim, user.id,
                                         payload.team_id, payload.task)
        return {
            "agent_id": payload.agent_id, "role": spec.role,
            "output": replay["synthesis"], "error": replay["error"],
            "elapsed_s": 0.0, "run_id": replay["run_id"],
            "deduplicated": True, "detail": replay["detail"],
        }
    claim_id = claim["id"] if claim else None
    reservation_ids = await _reserve_team_budget(
        user.id, payload.task, 1, model_id, claim_id)
    run_id = await begin_run(
        user_id=user.id, kind="team",
        title=f"{team.name} retry {spec.role} — {payload.task}",
        model=model_id, run_id=minted_run_id)
    status, error, steps = "done", None, []
    try:
        result = await _run_specialist(spec, payload.task, model_id, db, user_id=user.id)
        steps = _team_steps([], result.output or "")
        if result.error and not result.output:
            status, error = "error", result.error
    except Exception as exc:  # noqa: BLE001 — plain refusal, raw logged
        status, error = "error", plain_run_error(exc)
        import logging as _logging  # noqa: PLC0415
        _logging.getLogger("sangam.teams_routes").warning(
            "team retry failed", exc_info=True)
        raise HTTPException(status_code=502, detail=error) from exc
    finally:
        await close_run(run_id, user.id,
                        RunOutcome(status=status, error=error,
                                   steps=steps), {})
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await complete_run_idempotency(
            claim_id, "done" if status == "done" else "failed",
            resource_id=minted_run_id, outcome=status,
            detail=error or "")
    return {
        "agent_id": result.agent_id,
        "role": result.role,
        "output": result.output,
        "error": result.error,
        "elapsed_s": round(result.elapsed_s, 2),
        "run_id": minted_run_id,
        "deduplicated": False,
    }
