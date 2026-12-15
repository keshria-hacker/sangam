"""Phase 3 P3-63-F1 tests: probe follow-up — turn-outcome bug + Quality
creation forms (#46/#73 probe findings).

Finding 1: ``summarise_turn`` treated only ``answer`` steps as
completing a turn, but code-agent wrappers convert ``answer`` steps
into ``done`` steps on the recorded path, so completed code-agent
runs showed "Turn 1 · incomplete". The fix (D-F1-1): a ``done`` step
completes the turn only when it carries answer text — non-empty
content that is not the max-steps stop marker ``Reached max steps.
Stopping.`` (the loop stopped *without* an answer there, so that
turn is genuinely incomplete). Precedence is unchanged
(error > done/answer > denied > cancelled > incomplete), and
``split_turns`` still breaks only at ``answer`` steps — post-answer
steps (``behaviour_contract``, lifecycle ``stage``) are recorded
after the ``done`` step and must not spawn a trailing turn.

Finding 2: the Quality panel had no creation forms for criteria or
measurements and no per-version dataset detail view. The routes were
already tested in P3-63; what the suite can cover here is the UI
wiring (the forms exist, hit the right endpoints, and the collect
handler parses its responses — see the P3-63-F1 browser probe for
the end-to-end drive).
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.run_memory import (  # noqa: E402
    _what_worked_from_steps,
    extractive_run_summary,
    record_completed_run,
    split_turns,
    summarise_turn,
)


def _code_agent_steps():
    """Recorded steps of a completed code-agent run, as the probe saw
    them: thoughts, a ``done`` step carrying the answer text, then a
    post-answer ``behaviour_contract`` step."""
    return [
        {"kind": "thought", "content": "Plan: add a greeting helper next to greet"},
        {"kind": "tool_call", "content": "write file", "tool": "write_file"},
        {"kind": "tool_result", "content": "wrote greet.py"},
        {"kind": "done", "content": "Done. Added greet_hello beside greet."},
        {"kind": "behaviour_contract", "content": "Contract: surgical changes only"},
    ]


def test_done_step_with_answer_text_completes_turn():
    turn = summarise_turn("run-x", 0, _code_agent_steps())
    assert turn["outcome"] == "done"
    assert turn["step_count"] == 5
    assert turn["tools_used"] == ["write_file"]


def test_done_step_with_max_steps_marker_stays_incomplete():
    steps = [
        {"kind": "thought", "content": "Plan: add a greeting helper"},
        {"kind": "tool_call", "content": "write file", "tool": "write_file"},
        {"kind": "done", "content": "Reached max steps. Stopping."},
    ]
    assert summarise_turn("run-x", 0, steps)["outcome"] == "incomplete"


def test_done_step_with_empty_content_stays_incomplete():
    assert (
        summarise_turn("run-x", 0, [{"kind": "done", "content": "   "}])["outcome"] == "incomplete"
    )
    assert summarise_turn("run-x", 0, [{"kind": "done"}])["outcome"] == "incomplete"


def test_lifecycle_summary_done_step_completes_turn():
    steps = [
        {"kind": "stage", "content": "Stage completed: plan"},
        {
            "kind": "done",
            "content": "Lifecycle finished: plan=done, build=done. Plan tasks: 2 (2 done).",
        },
    ]
    assert summarise_turn("run-x", 0, steps)["outcome"] == "done"


def test_turn_without_answer_or_done_still_incomplete():
    steps = [
        {"kind": "thought", "content": "Plan: add a greeting helper"},
        {"kind": "tool_call", "content": "write file", "tool": "write_file"},
    ]
    assert summarise_turn("run-x", 0, steps)["outcome"] == "incomplete"


def test_precedence_error_over_done_denied_cancelled_unchanged():
    done = [{"kind": "done", "content": "Done. Added greet_hello."}]
    assert summarise_turn("run-x", 0, done)["outcome"] == "done"
    assert (
        summarise_turn("run-x", 0, done + [{"kind": "error", "content": "boom"}])["outcome"]
        == "error"
    )
    assert (
        summarise_turn("run-x", 0, done + [{"kind": "denied", "content": "no"}])["outcome"]
        == "done"
    )
    assert summarise_turn("run-x", 0, [{"kind": "denied", "content": "no"}])["outcome"] == "denied"
    assert (
        summarise_turn("run-x", 0, [{"kind": "cancelled", "content": "stop"}])["outcome"]
        == "cancelled"
    )
    # The old answer path still completes a turn.
    assert summarise_turn("run-x", 0, [{"kind": "answer", "content": "Done."}])["outcome"] == "done"


def test_split_turns_still_breaks_only_at_answer_steps():
    # A done step must NOT end a turn: the behaviour_contract step
    # recorded after it belongs to the same turn, not a trailing
    # "Turn 2 · incomplete".
    turns = split_turns(_code_agent_steps())
    assert len(turns) == 1
    assert [s["kind"] for s in turns[0]] == [
        "thought",
        "tool_call",
        "tool_result",
        "done",
        "behaviour_contract",
    ]


# ---------------------------------------------------------------------------
# Recorded path: a done code-agent run stores Turn 1 · done
# ---------------------------------------------------------------------------


async def _setup_db_async(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p63f1-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def _ensure_user(user_id: str = "user-a") -> None:
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        if await db.get(User, user_id) is None:
            db.add(User(id=user_id, username=user_id, password_salt="test", password_hash="test"))
            await db.commit()


async def _make_run_row(run_id: str, title: str = "Add a greeting helper") -> None:
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun

    async with AsyncSessionLocal() as db:
        db.add(
            AgentRun(
                id=run_id,
                user_id="user-a",
                kind="code-agent",
                title=title,
                model="mock::test",
                status="done",
                tokens=0,
                cost_usd=0.0,
                steps_json="[]",
                created_at=datetime.now(UTC),
            )
        )
        await db.commit()


@pytest.mark.asyncio
async def test_recorded_code_agent_run_turn_is_done(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    await _ensure_user()
    await _make_run_row("run-f1-done")
    result = await record_completed_run(
        run_id="run-f1-done", user_id="user-a", steps=_code_agent_steps(), outcome_status="done"
    )
    assert result is not None
    turns = result["summary"]["turn_summaries"]
    assert len(turns) == 1
    assert turns[0]["outcome"] == "done"


@pytest.mark.asyncio
async def test_recorded_max_steps_run_turn_is_incomplete(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    await _ensure_user()
    await _make_run_row("run-f1-maxsteps")
    steps = [
        {"kind": "thought", "content": "Plan: add a greeting helper"},
        {"kind": "done", "content": "Reached max steps. Stopping."},
    ]
    result = await record_completed_run(
        run_id="run-f1-maxsteps", user_id="user-a", steps=steps, outcome_status="done"
    )
    assert result is not None
    assert result["summary"]["turn_summaries"][0]["outcome"] == "incomplete"


# ---------------------------------------------------------------------------
# Quality-panel UI wiring (what the suite can cover; the browser probe
# drives the forms end to end)
# ---------------------------------------------------------------------------


def test_quality_panel_wires_creation_forms_and_dataset_detail():
    src = (_ROOT / "mainfiles/frontend/js/features/runs/quality.js").read_text(encoding="utf-8")
    # Criteria form (D-F1-2): posts to the per-capability criteria route.
    assert "data-quality-criteria" in src
    assert "/quality-loop/capabilities/" in src and "/criteria" in src
    # Measurement form: posts to the measurements route.
    assert "data-quality-measurement" in src
    assert "/quality-loop/measurements" in src
    # Dataset detail view: per-version button + existing version route.
    assert "data-quality-dataset-view" in src
    assert "/quality-loop/datasets/" in src and "/versions/" in src
    # Shared criterion-row builder used by all three forms.
    assert "data-criterion-row" in src
    assert "readCriteriaRows" in src
    # P3-63-F1 collect fix: apiPost returns a Response — the handler
    # must parse it, or its toast always reports v1 / 0 traces.
    # P29-UI22: parsing goes through jsonOrThrow, so a refused
    # collect is an error, never a success toast.
    assert "jsonOrThrow(await apiPost('/quality-loop/datasets'" in src
    assert (
        "jsonOrThrow(await apiPost(`/quality-loop/datasets/${encodeURIComponent(name)}/collect`" in src
    )


# ---------------------------------------------------------------------------
# P3-63-F2 — extractive summaries also take the final answer from a
# ``done`` step carrying answer text (same root cause as Finding 1:
# code-agent wrappers convert ``answer`` steps into ``done`` steps).
# ---------------------------------------------------------------------------


def test_run_summary_takes_final_answer_from_done_step():
    summary = extractive_run_summary(
        "Add a greeting helper",
        _code_agent_steps(),
        "done",
        [{"turn_index": 0, "outcome": "done"}],
    )
    assert "Final answer: Done. Added greet_hello beside greet." in summary


def test_run_summary_still_omits_final_answer_without_one():
    steps = [
        {"kind": "thought", "content": "Plan: add a greeting helper"},
        {"kind": "done", "content": "Reached max steps. Stopping."},
    ]
    summary = extractive_run_summary(
        "Add a greeting helper",
        steps,
        "incomplete",
        [{"turn_index": 0, "outcome": "incomplete"}],
    )
    assert "Final answer:" not in summary


def test_what_worked_takes_final_answer_from_done_step():
    assert (
        _what_worked_from_steps(_code_agent_steps())
        == "Tools used: write_file. Final answer: Done. Added greet_hello beside greet."
    )
