"""run_memory.py — run-memory: successful-approaches store, two-level
summariser, reflector, embedding-consistency guard (Phase 3 P3-64).

Adapted from the memory pattern of vxcontrol/pentagi (MIT): store
*successful approaches* (procedural memory — what worked) alongside
facts, summarise long flows at two levels, reflect on a completed
run, and treat embedding-provider consistency as a correctness
property. No pentesting capability, tool, or workflow is taken, and
no pentagi code is copied — the pattern is re-implemented in
Sangam's own Python/SQLite/Chroma stack.

Design (D-P64-2..D-P64-6):

* Approaches live in SQL (``run_approaches``) — reuse counts and
  outcomes need transactional updates, which Chroma metadata cannot
  do atomically. The approach text is ALSO mirrored into Sangam's
  existing vector memory as a procedural record (``memory/store.py``),
  so vector recall surfaces it; retrieval joins recall hits back to
  the SQL row and never shows an approach with no source run.
* Summaries are extractive-first (D-P64-3): turn summaries condensed
  from recorded steps by pure functions, aggregated into a run
  summary stored with the run (``run_summaries``). An LLM pass is an
  explicitly-labelled optional callable that degrades to the
  extractive summary when absent, empty, or failing — never inventing
  content.
* The reflector runs once per completed run (D-P64-4): ``record_``
  ``completed_run`` is idempotent per run id, and its note is a
  deterministic rule-based *suggestion*, labelled as such, never
  fact.
* Only runs that finished ``done`` contribute approaches (D-P64-2);
  failed/denied/cancelled runs do not — failures belong to the eval
  dataset, not the approaches store.
* Reuse is tracked in ``approach_reuses`` (D-P64-6): a retrieved
  approach marked reused on a new run, the run's terminal outcome
  updates the record, and an approach whose last 3 reuses all ended
  non-``done`` (or with no success in its last 5 reuses) is flagged
  for review — flagged, never hidden or deleted.
* Embedding consistency (D-P64-5) lives in ``embedding_guard.py``:
  a model change without a recorded re-embed degrades retrieval to
  keyword matching and surfaces a warning, never silently.

The single run-completion seam is ``record_completed_run``, called
from exactly one place: ``run_history.finish_run`` (one
clearly-marked block). It never raises and never breaks recording.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Text, select
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import AsyncSessionLocal, Base
from backend.models import AgentRun

logger = logging.getLogger("sangam.run_memory")

# The reflector note is a suggestion, never a fact. The label is part
# of the stored text so it survives every read path (UI, API, export).
REFLECTOR_LABEL = "Suggestion (not verified fact): "

# Reuse flag thresholds (D-P64-6): flagged when the last 3 reuses all
# ended non-"done", or when there are at least 5 reuses and none of
# the last 5 succeeded.
_STALE_LAST_N = 3
_STALE_WINDOW = 5

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "about",
        "after",
        "before",
        "when",
        "then",
        "than",
        "are",
        "was",
        "were",
        "been",
        "have",
        "has",
        "had",
        "will",
        "would",
        "can",
        "could",
        "should",
        "does",
        "did",
        "not",
        "but",
        "its",
        "our",
        "your",
        "their",
        "how",
        "what",
        "why",
        "use",
        "using",
        "used",
    }
)


# ---------------------------------------------------------------------------
# Tables (P3-59/60/61 lesson: NOT NULL flags here are what create_all
# produces, so the coordinator's Alembic revision must match them.)
# ---------------------------------------------------------------------------


class RunApproach(Base):
    """One successful approach, learned from one completed run."""

    __tablename__ = "run_approaches"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    # Runs carry no project id (AgentRun has none); approaches
    # recorded from a run are project-less unless a caller supplies
    # one. Retrieval filters on it only when given.
    project_id: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    goal: Mapped[str] = mapped_column(Text)
    plan_summary: Mapped[str] = mapped_column(Text, default="")
    what_worked: Mapped[str] = mapped_column(Text, default="")
    # Never empty for a stored approach: an approach with no source
    # run is never shown, and the write path refuses one.
    source_run_id: Mapped[str] = mapped_column(Text)
    # Id of the procedural mirror record in the vector memory
    # (memory/store.py), if the mirror succeeded.
    memory_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    reflector_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )


class RunSummary(Base):
    """The two-level summary of one completed run, stored with it."""

    __tablename__ = "run_summaries"

    run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    goal: Mapped[str] = mapped_column(Text, default="")
    outcome: Mapped[str] = mapped_column(Text, default="done")
    summary_text: Mapped[str] = mapped_column(Text, default="")
    turn_summaries_json: Mapped[str] = mapped_column(Text, default="[]")
    llm_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_source: Mapped[str] = mapped_column(Text, default="extractive")
    reflector_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class ApproachReuse(Base):
    """One reuse of an approach on a later run.

    ``outcome`` stays NULL until that run finishes; the terminal
    outcome is written by ``record_completed_run`` for the reused
    run, whatever it was — a failed reuse counts toward the stale
    flag just as a successful one counts against it.
    """

    __tablename__ = "approach_reuses"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    approach_id: Mapped[str] = mapped_column(Text, index=True)
    run_id: Mapped[str] = mapped_column(Text, index=True)
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


# ---------------------------------------------------------------------------
# Pure functions: turns, summaries, reflector, stale flag
# ---------------------------------------------------------------------------


def split_turns(steps: list[dict] | None) -> list[list[dict]]:
    """Split recorded steps into turns.

    A turn ends at each ``answer`` step (inclusive); steps after the
    last answer form the final turn. Steps that are not dicts are
    skipped, never invented.
    """
    turns: list[list[dict]] = []
    current: list[dict] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        current.append(step)
        if step.get("kind") == "answer":
            turns.append(current)
            current = []
    if current:
        turns.append(current)
    return turns


def _tools_used(turn_steps: list[dict]) -> list[str]:
    tools: list[str] = []
    for step in turn_steps:
        if step.get("kind") == "tool_call" and step.get("tool"):
            tool = str(step["tool"])
            if tool not in tools:
                tools.append(tool)
    return tools


def _done_step_completes(step: dict) -> bool:
    """Does a ``done`` step carry an answer (D-F1-1)?

    Code-agent wrappers convert ``answer`` steps into ``done`` steps
    carrying the answer text, and the lifecycle summary ``done`` step
    carries real completion text — both complete the turn. But the
    core loop's max-steps path yields a ``done`` step with the fixed
    literal ``Reached max steps. Stopping.`` — the loop stopped
    *without* an answer — and an empty ``done`` step carries no
    answer either. Both are genuinely incomplete (fail closed).
    """
    content = str(step.get("content") or "").strip()
    return bool(content) and content != "Reached max steps. Stopping."


def _final_answers(steps: list[dict]) -> list[str]:
    """Answer text from recorded steps, in order (P3-63-F2).

    Code-agent wrappers convert ``answer`` steps into ``done`` steps
    carrying the answer text, so a ``done`` step that completes the
    turn (D-F1-1 rule) counts as a final answer too. Max-steps and
    empty ``done`` steps carry no answer and are excluded.
    """
    answers: list[str] = []
    for s in steps or []:
        if not isinstance(s, dict):
            continue
        content = str(s.get("content") or "").strip()
        if not content:
            continue
        if s.get("kind") == "answer" or (s.get("kind") == "done" and _done_step_completes(s)):
            answers.append(content)
    return answers


def summarise_turn(run_id: str, turn_index: int, turn_steps: list[dict]) -> dict:
    """Extractive summary of one turn, from its recorded steps only."""
    tools = _tools_used(turn_steps)
    first = ""
    for step in turn_steps:
        content = str(step.get("content") or "").strip()
        if content:
            first = content
            break
    kinds = [str(s.get("kind") or "") for s in turn_steps]
    if "error" in kinds:
        outcome = "error"
    elif "answer" in kinds or any(
        s.get("kind") == "done" and _done_step_completes(s) for s in turn_steps
    ):
        outcome = "done"
    elif "denied" in kinds:
        outcome = "denied"
    elif "cancelled" in kinds:
        outcome = "cancelled"
    else:
        outcome = "incomplete"
    return {
        "run_id": run_id,
        "turn_index": turn_index,
        "goal_fragment": first[:200],
        "tools_used": tools,
        "outcome": outcome,
        "step_count": len(turn_steps),
    }


def extractive_run_summary(
    goal: str, steps: list[dict], outcome: str, turn_summaries: list[dict]
) -> str:
    """The deterministic run summary: condensed from recorded steps.

    Only what the steps say — goals, tool calls, outcomes — is
    included, so the summary is available with no model at all.
    """
    tools: list[str] = []
    for step in steps or []:
        if isinstance(step, dict) and step.get("kind") == "tool_call" and step.get("tool"):
            tool = str(step["tool"])
            if tool not in tools:
                tools.append(tool)
    answers = _final_answers(steps)
    parts = [
        f"Goal: {(goal or '').strip() or '(no goal recorded)'}",
        f"Outcome: {outcome}.",
        f"{len(turn_summaries)} turn(s), {len(steps or [])} recorded step(s).",
    ]
    parts.append("Tools used: " + (", ".join(tools) if tools else "none") + ".")
    if answers:
        parts.append(f"Final answer: {answers[-1][:300]}")
    return " ".join(parts)


def summarise_run(
    goal: str,
    steps: list[dict],
    outcome: str,
    turn_summaries: list[dict],
    llm_summarise: Any = None,
) -> dict:
    """Build the run summary (D-P64-3).

    ``llm_summarise`` is an optional callable ``(goal, steps_text) ->
    str | None``. When it is absent, returns nothing usable, or
    raises, the extractive summary stands and ``summary_source``
    stays ``"extractive"`` — the LLM pass degrades honestly and
    never invents content.
    """
    extractive = extractive_run_summary(goal, steps, outcome, turn_summaries)
    llm_text: str | None = None
    source = "extractive"
    if llm_summarise is not None:
        try:
            steps_text = "\n".join(
                f"{s.get('kind')}: {str(s.get('content') or '')[:500]}"
                for s in steps or []
                if isinstance(s, dict)
            )
            candidate = llm_summarise(goal, steps_text)
            if isinstance(candidate, str) and candidate.strip():
                llm_text = candidate.strip()[:2000]
                source = "llm"
        except Exception:  # noqa: BLE001 — LLM failure degrades, never breaks
            logger.warning("LLM summariser failed; using extractive summary", exc_info=True)
            llm_text = None
            source = "extractive"
    return {
        "goal": goal or "",
        "outcome": outcome,
        "summary_text": extractive,
        "llm_summary": llm_text,
        "summary_source": source,
        "turn_summaries": turn_summaries,
    }


def reflect_on_run(goal: str, steps: list[dict], outcome: str) -> str | None:
    """Deterministic reflector: what to do differently next time.

    Rule-based, from the recorded steps only — no model, no
    invention. Returns None for a clean run (nothing to change).
    The note is a suggestion, labelled as such in the stored text;
    it is never presented as fact. PentAGI's own reflector is an
    in-loop recovery agent (steers a stuck agent back to tool calls
    after 3 failed attempts); Sangam's is the post-run adaptation of
    that idea — once per completed run, not per turn.
    """
    steps = [s for s in (steps or []) if isinstance(s, dict)]
    notes: list[str] = []
    # Repeated identical tool calls in a row — the loop pattern the
    # reflector exists to catch.
    run_length = 1
    worst_tool = ""
    worst_run = 0
    previous = ""
    for step in steps:
        tool = str(step.get("tool") or "") if step.get("kind") == "tool_call" else ""
        if tool and tool == previous:
            run_length += 1
        else:
            run_length = 1
        if run_length > worst_run:
            worst_run = run_length
            worst_tool = tool
        previous = tool
    if worst_run >= 3 and worst_tool:
        notes.append(
            f"the run repeated the {worst_tool} tool {worst_run} times in a "
            "row; next time, vary the approach after the second identical "
            "call instead of retrying it"
        )
    errors = [s for s in steps if s.get("kind") == "error"]
    if errors:
        first = str(errors[0].get("content") or "")[:160]
        notes.append(
            f"{len(errors)} step(s) ended in error"
            + (f" (first: {first})" if first else "")
            + "; next time, check the failing step before retrying"
        )
    if any(s.get("kind") == "denied" for s in steps):
        notes.append(
            "the run was stopped at an approval gate; next time, "
            "confirm the gated action with the reviewer before "
            "starting it"
        )
    if outcome == "done" and len(steps) > 20 and not any(s.get("kind") == "answer" for s in steps):
        notes.append(
            "the run took over 20 steps without an answer step; "
            "next time, ask for a summary checkpoint earlier"
        )
    if not notes:
        return None
    return REFLECTOR_LABEL + " ".join(notes)


def needs_review_from_outcomes(outcomes: list[str | None]) -> bool:
    """Stale-approach flag (D-P64-6), from most-recent-first outcomes.

    Flagged when the last 3 reuses all ended non-``done``, or when
    there are at least 5 reuses and none of the last 5 succeeded.
    A pending reuse (outcome None) counts as non-``done``: an
    unfinished reuse is not a success.
    """
    recent = list(outcomes or [])
    last_three_failed = len(recent) >= _STALE_LAST_N and all(
        o != "done" for o in recent[:_STALE_LAST_N]
    )
    window_failed = len(recent) >= _STALE_WINDOW and all(
        o != "done" for o in recent[:_STALE_WINDOW]
    )
    return last_three_failed or window_failed


# ---------------------------------------------------------------------------
# Similarity: embedding cosine, keyword-overlap fallback
# ---------------------------------------------------------------------------


def _token_set(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if len(w) >= 3 and w not in _STOPWORDS}


def _keyword_score(query: str, candidate: str) -> float:
    query_tokens = _token_set(query)
    if not query_tokens:
        return 0.0
    return len(query_tokens & _token_set(candidate)) / len(query_tokens)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _rank_by_embedding(
    goal: str, rows: list[RunApproach], embed_fn: Any
) -> list[tuple[RunApproach, float]]:
    """Rank rows by cosine similarity of embeddings (shared embedder).

    Raises on any embedding failure so the caller can fall back to
    keyword overlap — a failed embedder degrades, never breaks.
    """
    texts = [goal] + [row.goal or "" for row in rows]
    vectors = embed_fn(texts)
    if len(vectors) != len(texts):
        raise ValueError("embedder returned the wrong number of vectors")
    query = [float(x) for x in vectors[0]]
    ranked: list[tuple[RunApproach, float]] = []
    for row, vector in zip(rows, vectors[1:], strict=True):
        ranked.append((row, _cosine(query, [float(x) for x in vector])))
    ranked.sort(key=lambda item: item[1], reverse=True)
    return ranked


def _default_embed_fn(texts: list[str]) -> list[Any]:
    from backend.embeddings import embed_texts  # noqa: PLC0415 — lazy: embeddings imports chromadb

    return embed_texts(texts)


def _under_test() -> bool:
    return os.environ.get("TEST_MODE") == "1" or "PYTEST_CURRENT_TEST" in os.environ


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------


def _reuse_stats(reuses: list[ApproachReuse]) -> dict:
    ordered = sorted(reuses, key=lambda r: r.created_at or datetime.min, reverse=True)
    outcomes = [r.outcome for r in ordered]
    last_outcome = next((o for o in outcomes if o is not None), None)
    return {
        "reuse_count": len(ordered),
        "last_outcome": last_outcome,
        "needs_review": needs_review_from_outcomes(outcomes),
    }


def approach_to_dict(row: RunApproach, reuses: list[ApproachReuse] | None = None) -> dict:
    """The public approach shape (D-P64-3), with reuse stats.

    ``reflector_note`` carries the suggestion label in its text, and
    ``reflector_kind`` names it, so no read path can present the note
    as fact.
    """
    stats = _reuse_stats(reuses or [])
    return {
        "id": row.id,
        "project_id": row.project_id,
        "goal": row.goal,
        "plan_summary": row.plan_summary,
        "what_worked": row.what_worked,
        "source_run_id": row.source_run_id,
        "reflector_note": row.reflector_note,
        "reflector_kind": "suggestion" if row.reflector_note else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        **stats,
    }


def summary_to_dict(row: RunSummary) -> dict:
    try:
        turns = json.loads(row.turn_summaries_json or "[]")
    except (ValueError, TypeError, RecursionError):
        turns = []
    return {
        "run_id": row.run_id,
        "goal": row.goal,
        "outcome": row.outcome,
        "summary_text": row.summary_text,
        "turn_summaries": turns if isinstance(turns, list) else [],
        "llm_summary": row.llm_summary,
        "summary_source": row.summary_source,
        "reflector_note": row.reflector_note,
        "reflector_kind": "suggestion" if row.reflector_note else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


# ---------------------------------------------------------------------------
# The single run-completion seam
# ---------------------------------------------------------------------------


async def _mirror_approach_to_memory(
    *, user_id: str, run_id: str, goal: str, what_worked: str, reflector_note: str | None
) -> str | None:
    """Mirror the approach text into the existing vector memory.

    Best-effort: a failed mirror never breaks run recording, and the
    SQL row stays the source of truth (``memory_id`` is NULL when
    the mirror did not happen). Skipped under tests so no test run
    ever writes into the developer's Chroma database.
    """
    if _under_test():
        return None
    try:
        from backend.memory.models import MemoryKind  # noqa: PLC0415 — lazy
        from backend.memory.store import save_memory  # noqa: PLC0415 — lazy

        content = f"Successful approach for: {goal}\nWhat worked: {what_worked}"
        if reflector_note:
            content += f"\n{reflector_note}"
        record = await save_memory(
            content, kind=MemoryKind.PROCEDURAL, chat_id=run_id, user_id=user_id
        )
    except Exception:  # noqa: BLE001 — mirror never breaks recording
        logger.warning("run-memory mirror failed for run %s", run_id, exc_info=True)
        return None
    else:
        return record.id if record is not None else None


async def _close_pending_reuses(db: Any, run_id: str, outcome_status: str) -> None:
    """Write a finished run's terminal outcome onto its reuse rows."""
    pending = (
        (
            await db.execute(
                select(ApproachReuse).where(
                    ApproachReuse.run_id == run_id, ApproachReuse.outcome.is_(None)
                )
            )
        )
        .scalars()
        .all()
    )
    for reuse in pending:
        reuse.outcome = outcome_status


def _plan_summary_from_steps(recorded_steps: list[dict]) -> str:
    """Plan: the recorded stage steps, else the first thought."""
    plan_bits = [
        str(s.get("content") or "").strip()
        for s in recorded_steps
        if s.get("kind") == "stage" and str(s.get("content") or "").strip()
    ]
    if not plan_bits:
        plan_bits = [
            str(s.get("content") or "").strip()
            for s in recorded_steps
            if s.get("kind") == "thought" and str(s.get("content") or "").strip()
        ][:1]
    return " ".join(plan_bits)[:1000]


def _what_worked_from_steps(recorded_steps: list[dict]) -> str:
    tools = _tools_used(recorded_steps)
    answers = _final_answers(recorded_steps)
    what_worked = "Tools used: " + (", ".join(tools) if tools else "none") + "."
    if answers:
        what_worked += f" Final answer: {answers[-1][:300]}"
    return what_worked


async def _record_success(  # noqa: PLR0913 — one call site, one purpose
    db: Any,
    *,
    run_id: str,
    user_id: str,
    project_id: str | None,
    steps: list[dict] | None,
    outcome_status: str,
) -> dict:
    """Store the two-level summary + approach for a ``done`` run.

    Idempotent per run id: a second call returns the stored summary
    instead of a second approach or a second reflector note (the
    reflector runs once per completed run, D-P64-4).
    """
    existing = await db.get(RunSummary, run_id)
    if existing is not None:
        approach = (
            (
                await db.execute(
                    select(RunApproach).where(
                        RunApproach.source_run_id == run_id, RunApproach.user_id == user_id
                    )
                )
            )
            .scalars()
            .first()
        )
        return {
            "summary": summary_to_dict(existing),
            "approach": approach_to_dict(approach) if approach else None,
            "already_recorded": True,
        }
    run_row = await db.get(AgentRun, run_id)
    run_goal = (run_row.title if run_row is not None else "") or ""
    recorded_steps = [s for s in (steps or []) if isinstance(s, dict)]
    turns = split_turns(recorded_steps)
    turn_summaries = [summarise_turn(run_id, i, turn) for i, turn in enumerate(turns)]
    summary = summarise_run(run_goal, recorded_steps, outcome_status, turn_summaries)
    reflector_note = reflect_on_run(run_goal, recorded_steps, outcome_status)
    plan_summary = _plan_summary_from_steps(recorded_steps)
    what_worked = _what_worked_from_steps(recorded_steps)
    memory_id = await _mirror_approach_to_memory(
        user_id=user_id,
        run_id=run_id,
        goal=run_goal,
        what_worked=what_worked,
        reflector_note=reflector_note,
    )
    summary_row = RunSummary(
        run_id=run_id,
        user_id=user_id,
        goal=run_goal,
        outcome=outcome_status,
        summary_text=summary["summary_text"],
        turn_summaries_json=json.dumps(turn_summaries),
        llm_summary=summary["llm_summary"],
        summary_source=summary["summary_source"],
        reflector_note=reflector_note,
    )
    approach_row = RunApproach(
        id=f"appr-{uuid.uuid4().hex[:12]}",
        user_id=user_id,
        project_id=project_id,
        goal=run_goal,
        plan_summary=plan_summary,
        what_worked=what_worked,
        source_run_id=run_id,
        memory_id=memory_id,
        reflector_note=reflector_note,
    )
    db.add(summary_row)
    db.add(approach_row)
    return {
        "summary": summary_to_dict(summary_row),
        "approach": approach_to_dict(approach_row),
        "already_recorded": False,
    }


async def record_completed_run(
    *,
    run_id: str,
    user_id: str,
    project_id: str | None = None,
    steps: list[dict] | None = None,
    outcome_status: str,
) -> dict | None:
    """Record one finished run into run-memory. Never raises.

    The ONE function the run-completion path calls (from
    ``run_history.finish_run``). Two jobs, in order:

    1. For ANY terminal outcome, close out pending reuses of this
       run: the run's outcome is written onto its reuse rows, so a
       failed reuse counts toward the stale flag.
    2. Only for ``done``: build the two-level summary, run the
       reflector once, and store the successful approach. Idempotent
       per run id — a second call returns the stored summary instead
       of recording a second approach or a second reflector note.
    """
    try:
        async with AsyncSessionLocal() as db:
            await _close_pending_reuses(db, run_id, outcome_status)
            if outcome_status != "done":
                # The commit stays inside the try so a commit failure
                # is caught by this handler too.
                await db.commit()
                return None
            result = await _record_success(
                db,
                run_id=run_id,
                user_id=user_id,
                project_id=project_id,
                steps=steps,
                outcome_status=outcome_status,
            )
            await db.commit()
            return result
    except Exception:  # noqa: BLE001 — recording never breaks the run
        logger.warning("record_completed_run failed for run %s", run_id, exc_info=True)
        return None


# ---------------------------------------------------------------------------
# Retrieval + reuse
# ---------------------------------------------------------------------------


async def _vector_recall_order(*, user_id: str, goal: str, top_k: int) -> dict[str, int]:
    """Memory-id -> rank from vector recall; {} when unavailable.

    Skipped under tests so no test run touches the developer's
    Chroma database; the SQL ranking below still exercises.
    """
    if _under_test():
        return {}
    try:
        from backend.memory.models import MemoryKind  # noqa: PLC0415 — lazy
        from backend.memory.retrieval import recall  # noqa: PLC0415 — lazy

        records = await recall(
            goal,
            user_id=user_id,
            kinds=[MemoryKind.PROCEDURAL],
            top_k=max(top_k * 3, 5),
            touch=False,
        )
        return {record.id: i for i, record in enumerate(records)}
    except Exception:  # noqa: BLE001 — recall degrades to ranking
        logger.warning("vector recall failed during retrieval", exc_info=True)
        return {}


def _rank_rows(
    goal: str,
    rows: list[RunApproach],
    *,
    embed_fn: Any,
    guard_changed: bool,
    vector_order: dict[str, int],
) -> tuple[list[RunApproach], str]:
    """Rank rows: vector recall order, else embedding cosine, else keywords.

    When the embedding guard reports a model change, embedding
    ranking is skipped outright (stored vectors belong to the old
    model) and retrieval degrades to keyword matching.
    """
    if vector_order:
        recalled = [row for row in rows if row.memory_id and row.memory_id in vector_order]
        if recalled:
            recalled.sort(key=lambda row: vector_order[row.memory_id])
            return recalled, "vector"
    if not guard_changed:
        try:
            fn = embed_fn if embed_fn is not None else _default_embed_fn
            scored = _rank_by_embedding(goal, rows, fn)
            return [row for row, score in scored if score > 0.0], "embedding"
        except Exception:  # noqa: BLE001 — keyword fallback
            logger.warning("embedding ranking failed; keyword fallback", exc_info=True)
    scored_kw = sorted(rows, key=lambda row: _keyword_score(goal, row.goal or ""), reverse=True)
    return [row for row in scored_kw if _keyword_score(goal, row.goal or "") > 0.0], "keyword"


async def retrieve_approaches(
    *,
    user_id: str,
    goal: str,
    project_id: str | None = None,
    top_k: int = 5,
    embed_fn: Any = None,
) -> dict:
    """Retrieve approaches similar to a new task's goal.

    Vector recall first (the mirrored procedural records in the
    existing vector memory), embedding-cosine ranking over the SQL
    rows second, keyword overlap last. An approach is returned only
    when its source run still exists — an approach with no source
    run is never shown. When the embedding guard reports a model
    change, embedding ranking is skipped (stored vectors belong to
    the old model) and retrieval degrades to keyword matching, with
    the warning surfaced — never silent.
    """
    goal = (goal or "").strip()
    if not goal:
        return {"approaches": [], "embedding_warning": None, "source": "none"}
    warning: str | None = None
    guard_changed = False
    try:
        from backend.embedding_guard import get_consistency_status  # noqa: PLC0415 — lazy

        guard = await get_consistency_status()
        if guard.get("status") == "model_changed":
            guard_changed = True
            warning = str(guard.get("message") or "")
    except Exception:  # noqa: BLE001 — guard failure degrades, never breaks
        logger.warning("embedding guard check failed during retrieval", exc_info=True)
    try:
        async with AsyncSessionLocal() as db:
            query = select(RunApproach).where(RunApproach.user_id == user_id)
            if project_id:
                query = query.where(RunApproach.project_id == project_id)
            rows = (await db.execute(query)).scalars().all()
            rows = [row for row in rows if (row.source_run_id or "").strip()]
            if not rows:
                return {"approaches": [], "embedding_warning": warning, "source": "none"}
            # The source run must still exist.
            source_ids = {row.source_run_id for row in rows}
            alive = set(
                (await db.execute(select(AgentRun.id).where(AgentRun.id.in_(source_ids))))
                .scalars()
                .all()
            )
            rows = [row for row in rows if row.source_run_id in alive]
            if not rows:
                return {"approaches": [], "embedding_warning": warning, "source": "none"}
            reuse_map: dict[str, list[ApproachReuse]] = {}
            reuse_rows = (
                (
                    await db.execute(
                        select(ApproachReuse).where(
                            ApproachReuse.approach_id.in_([row.id for row in rows])
                        )
                    )
                )
                .scalars()
                .all()
            )
            for reuse in reuse_rows:
                reuse_map.setdefault(reuse.approach_id, []).append(reuse)
            vector_order = {}
            if not guard_changed:
                vector_order = await _vector_recall_order(user_id=user_id, goal=goal, top_k=top_k)
            ranked, source = _rank_rows(
                goal,
                rows,
                embed_fn=embed_fn,
                guard_changed=guard_changed,
                vector_order=vector_order,
            )
            out = [
                approach_to_dict(row, reuse_map.get(row.id, [])) for row in ranked[: max(1, top_k)]
            ]
            return {"approaches": out, "embedding_warning": warning, "source": source}
    except Exception:  # noqa: BLE001 — retrieval never raises
        logger.warning("retrieve_approaches failed", exc_info=True)
        return {"approaches": [], "embedding_warning": warning, "source": "none"}


async def mark_approach_reused(*, approach_id: str, user_id: str, run_id: str) -> bool:
    """Mark an approach as reused on a new run (D-P64-6).

    Creates a pending reuse row; the run's terminal outcome is
    written onto it by ``record_completed_run`` when that run
    finishes. Refuses unknown ids and other owners' approaches.
    """
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(RunApproach, approach_id)
            if row is None or row.user_id != user_id:
                return False
            existing = (
                (
                    await db.execute(
                        select(ApproachReuse).where(
                            ApproachReuse.approach_id == approach_id, ApproachReuse.run_id == run_id
                        )
                    )
                )
                .scalars()
                .first()
            )
            if existing is not None:
                return True
            db.add(
                ApproachReuse(
                    id=f"reuse-{uuid.uuid4().hex[:12]}", approach_id=approach_id, run_id=run_id
                )
            )
            await db.commit()
            return True
    except Exception:  # noqa: BLE001
        logger.warning("mark_approach_reused failed", exc_info=True)
        return False


async def get_run_memory(*, run_id: str, user_id: str) -> dict:
    """The stored summary + approach for one run (Runs UI detail)."""
    try:
        async with AsyncSessionLocal() as db:
            summary = await db.get(RunSummary, run_id)
            if summary is None or summary.user_id != user_id:
                return {"summary": None, "approach": None}
            approach = (
                (
                    await db.execute(
                        select(RunApproach).where(
                            RunApproach.source_run_id == run_id, RunApproach.user_id == user_id
                        )
                    )
                )
                .scalars()
                .first()
            )
            reuses: list[ApproachReuse] = []
            if approach is not None:
                reuses = (
                    (
                        await db.execute(
                            select(ApproachReuse).where(ApproachReuse.approach_id == approach.id)
                        )
                    )
                    .scalars()
                    .all()
                )
            return {
                "summary": summary_to_dict(summary),
                "approach": approach_to_dict(approach, reuses) if approach else None,
            }
    except Exception:  # noqa: BLE001
        logger.warning("get_run_memory failed for run %s", run_id, exc_info=True)
        return {"summary": None, "approach": None}
