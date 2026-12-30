"""
teams/runner.py — fan-out / fan-in team execution (the teams engine pattern).

Each specialist runs as an independent LLM call with its role prompt;
specialists run concurrently via asyncio.gather, then the coordinator
synthesizes. Failures are per-agent: a failed specialist is reported as
such and the coordinator works with what succeeded.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import AsyncSessionLocal
from .definitions import AgentSpec, TeamDefinition, get_team
from ..feature_flags import is_enabled
from backend.run_history import plain_run_error

logger = logging.getLogger(__name__)


class TeamError(RuntimeError):
    """A team run failed in a way the user can act on."""


@dataclass
class AgentResult:
    agent_id: str
    role: str
    output: str = ""
    error: str | None = None
    elapsed_s: float = 0.0

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass
class TeamResult:
    team_id: str
    task: str
    synthesis: str = ""
    specialists: list[AgentResult] = field(default_factory=list)
    elapsed_s: float = 0.0
    error: str | None = None
    # SG-0139: the model that received the task + specialist outputs.
    model_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "team_id": self.team_id,
            "task": self.task,
            "model": self.model_id,
            "provider": self.model_id.split("::", 1)[0] if self.model_id and "::" in self.model_id else None,
            "synthesis": self.synthesis,
            "specialists": [
                {
                    "agent_id": r.agent_id,
                    "role": r.role,
                    "output": r.output,
                    "error": r.error,
                    "elapsed_s": round(r.elapsed_s, 2),
                }
                for r in self.specialists
            ],
            "elapsed_s": round(self.elapsed_s, 2),
            "error": self.error,
        }


async def _complete_once(
    model_id: str,
    messages: list[dict],
    db: Any,
    temperature: float,
    max_tokens: int = 2000,
    user_id: str | None = None,
) -> str:
    """Collect a streamed completion into a single string."""
    from ..llm import stream_completion

    parts: list[str] = []
    async for chunk in stream_completion(
        model_id, messages, db, temperature=temperature, max_tokens=max_tokens,
        user_id=user_id,
    ):
        text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
        if text:
            parts.append(text)
    return "".join(parts).strip()


async def _run_specialist(
    spec: AgentSpec,
    task: str,
    model_id: str,
    db: Any,
    user_id: str | None = None,
) -> AgentResult:
    started = time.monotonic()
    try:
        output = await _complete_once(
            model_id,
            [
                {"role": "system", "content": spec.system_prompt},
                {"role": "user", "content": task},
            ],
            db,
            temperature=spec.temperature,
            user_id=user_id,
        )
        if not output:
            return AgentResult(spec.id, spec.role, error="That helper gave no answer. Try again, "
                            "or pick another model.", elapsed_s=time.monotonic() - started)
        return AgentResult(spec.id, spec.role, output=output, elapsed_s=time.monotonic() - started)
    except Exception as exc:  # noqa: BLE001 — per-agent failure, not fatal
        logger.warning("specialist %s failed: %s", spec.id, exc)
        return AgentResult(spec.id, spec.role, error=plain_run_error(exc), elapsed_s=time.monotonic() - started)


def _fanout_sessions(db: Any, count: int) -> tuple[list[Any], bool]:
    """One session per fan-out specialist when ``db`` is a real session.

    Phase 3 P3-65-F1: an ``AsyncSession`` is not safe for concurrent
    use — the specialists share one under ``asyncio.gather`` and each
    one's provider key resolution does ``await db.execute(...)`` on
    it, which SQLAlchemy rejects ("This session is provisioning a new
    connection; concurrent operations are not permitted"). Each
    specialist therefore gets its own session from the factory; the
    second return value says whether the caller must close them.
    Anything that is not a real session (``None`` in tests, mocks)
    keeps being shared as before — the provider path never touches
    it concurrently in that case, and no behaviour changes.
    """
    if isinstance(db, AsyncSession):
        return [AsyncSessionLocal() for _ in range(count)], True
    return [db] * count, False


async def run_team(
    team_id: str,
    task: str,
    model_id: str,
    db: Any,
    max_tokens: int = 2000,
    user_id: str | None = None,
) -> TeamResult:
    """Run a team: fan-out to specialists, fan-in through the coordinator."""

    if not is_enabled("multi_agent"):
        raise TeamError("Team runs are not turned on here.")
    team: TeamDefinition | None = get_team(team_id)
    if team is None:
        raise TeamError(plain_run_error("unknown team"))
    task = (task or "").strip()
    if not task:
        raise TeamError("Write the task first.")
    if not model_id:
        raise TeamError("No model available. Add a provider key "
                        "or start a local model, then try again.")

    started = time.monotonic()
    # Fan-out: specialists run concurrently (the teams engine pattern).
    # Each specialist gets its own session when the caller passed a
    # real one (P3-65-F1: a shared AsyncSession cannot serve concurrent
    # db.execute calls from the provider key resolution inside each
    # specialist). The provider path's DB use is read-only selects, so
    # separate sessions change no write/commit behaviour; the fan-in
    # coordinator below keeps the caller's original session.
    sessions, sessions_owned = _fanout_sessions(db, len(team.specialists))
    try:
        specialist_results = await asyncio.gather(
            *(
                _run_specialist(spec, task, model_id, session, user_id=user_id)
                for spec, session in zip(team.specialists, sessions, strict=True)
            )
        )
    finally:
        if sessions_owned:
            for session in sessions:
                await session.close()
    succeeded = [r for r in specialist_results if r.ok and r.output]
    if not succeeded:
        return TeamResult(
            team_id, task, specialists=list(specialist_results),
            elapsed_s=time.monotonic() - started,
            error="None of the helpers could answer, so this "
                  "team run stopped. Try again, or pick "
                  "another model.",
            model_id=model_id,
        )

    # Fan-in: coordinator synthesizes.
    combined = "\n\n".join(
        f"## {r.role}\n{r.output}" for r in succeeded
    )
    try:
        synthesis = await _complete_once(
            model_id,
            [
                {"role": "system", "content": team.coordinator_prompt},
                {
                    "role": "user",
                    "content": f"Original task: {task}\n\nSpecialist outputs:\n{combined}",
                },
            ],
            db,
            temperature=0.5,
            max_tokens=max_tokens,
            user_id=user_id,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("coordinator failed: %s", exc)
        return TeamResult(
            team_id, task, specialists=list(specialist_results),
            elapsed_s=time.monotonic() - started,
            error=plain_run_error(exc),
            model_id=model_id,
        )
    return TeamResult(
        team_id, task, synthesis=synthesis,
        specialists=list(specialist_results),
        elapsed_s=time.monotonic() - started,
        model_id=model_id,
    )
