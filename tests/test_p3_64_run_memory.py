"""Phase 3 P3-64 tests: run-memory — successful-approaches store,
two-level summariser, reflector, embedding-consistency guard (#73).

Covers the approaches store (only ``done`` runs contribute; failed
runs do not; retrieval by goal similarity returns the approach with
its source run; an approach with no source run is never shown),
two-level summarisation (turn summaries from recorded steps, run
summary aggregates them, extractive default works with no model,
LLM pass degrades honestly when absent/failing/empty), the
reflector (once per completed run, note stored with the approach
and surfaced on retrieval, labelled as a suggestion), the embedding
guard (model change without re-embed blocks, re-embed recorded
clears it), the reuse lifecycle (retrieved approach marked reused
on the new run, outcome updates the record, repeatedly-failing
approach flagged for review), the ``finish_run`` seam (one call,
done creates, error does not), and the routes (summary, approaches,
reuse, guard) via TestClient.
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import run_memory  # noqa: E402 — registers the tables
from backend.embedding_guard import (  # noqa: E402 — registers the guard table
    check_consistency,
    get_consistency_status,
    record_reembed,
)
from backend.run_memory import (  # noqa: E402
    get_run_memory,
    mark_approach_reused,
    needs_review_from_outcomes,
    record_completed_run,
    reflect_on_run,
    retrieve_approaches,
    split_turns,
    summarise_run,
    summarise_turn,
)


def _steps():
    return [
        {
            "kind": "thought",
            "content": "Plan: add a greeting helper next to greet",
            "ts": "2026-12-10T00:00:01+00:00",
        },
        {
            "kind": "tool_call",
            "content": "write file",
            "tool": "write_file",
            "ts": "2026-12-10T00:00:02+00:00",
        },
        {"kind": "tool_result", "content": "wrote greet.py", "ts": "2026-12-10T00:00:03+00:00"},
        {
            "kind": "answer",
            "content": "Done. Added greet_hello beside greet.",
            "ts": "2026-12-10T00:00:04+00:00",
        },
        {"kind": "thought", "content": "Now add a test for it", "ts": "2026-12-10T00:00:05+00:00"},
        {
            "kind": "tool_call",
            "content": "write test",
            "tool": "write_file",
            "ts": "2026-12-10T00:00:06+00:00",
        },
        {
            "kind": "answer",
            "content": "Done. Test added and passing.",
            "ts": "2026-12-10T00:00:07+00:00",
        },
    ]


def _fake_embed(texts):
    """Deterministic 2-D embedder: greeting-like texts point one way."""
    return [[1.0, 0.0] if "greeting" in t.lower() else [0.0, 1.0] for t in texts]


# ---------------------------------------------------------------------------
# Pure functions: turns, summaries, reflector, stale flag
# ---------------------------------------------------------------------------


def test_split_turns_breaks_at_answer_steps():
    turns = split_turns(_steps())
    assert len(turns) == 2
    assert [s["kind"] for s in turns[0]] == ["thought", "tool_call", "tool_result", "answer"]
    assert turns[1][0]["kind"] == "thought"
    assert split_turns([]) == []
    assert split_turns(None) == []


def test_turn_summary_is_extractive_from_steps():
    turn = summarise_turn("run-x", 0, split_turns(_steps())[0])
    assert turn == {
        "run_id": "run-x",
        "turn_index": 0,
        "goal_fragment": "Plan: add a greeting helper next to greet",
        "tools_used": ["write_file"],
        "outcome": "done",
        "step_count": 4,
    }
    error_turn = summarise_turn(
        "run-x",
        1,
        [{"kind": "tool_call", "tool": "run_tests"}, {"kind": "error", "content": "tests failed"}],
    )
    assert error_turn["outcome"] == "error"
    assert error_turn["tools_used"] == ["run_tests"]


def test_run_summary_aggregates_turns_without_a_model():
    steps = _steps()
    turns = [summarise_turn("run-x", i, t) for i, t in enumerate(split_turns(steps))]
    summary = summarise_run("Add a greeting helper", steps, "done", turns)
    assert summary["summary_source"] == "extractive"
    assert summary["llm_summary"] is None
    assert "Add a greeting helper" in summary["summary_text"]
    assert "2 turn(s), 7 recorded step(s)" in summary["summary_text"]
    assert "write_file" in summary["summary_text"]
    assert len(summary["turn_summaries"]) == 2


def test_llm_pass_degrades_honestly():
    steps = _steps()
    turns = [summarise_turn("run-x", i, t) for i, t in enumerate(split_turns(steps))]

    def _good_llm(goal, steps_text):
        return "LLM: the helper was added beside greet."

    good = summarise_run("Add a greeting helper", steps, "done", turns, llm_summarise=_good_llm)
    assert good["summary_source"] == "llm"
    assert good["llm_summary"] == "LLM: the helper was added beside greet."
    # The extractive summary still stands underneath.
    assert "2 turn(s)" in good["summary_text"]

    def _raising_llm(goal, steps_text):
        raise RuntimeError("no model available")

    degraded = summarise_run(
        "Add a greeting helper", steps, "done", turns, llm_summarise=_raising_llm
    )
    assert degraded["summary_source"] == "extractive"
    assert degraded["llm_summary"] is None

    def _empty_llm(goal, steps_text):
        return "   "

    empty = summarise_run("Add a greeting helper", steps, "done", turns, llm_summarise=_empty_llm)
    assert empty["summary_source"] == "extractive"
    assert empty["llm_summary"] is None


def test_reflector_flags_repeated_tool_and_errors_as_suggestion():
    steps = [
        {"kind": "tool_call", "tool": "run_tests"},
        {"kind": "tool_call", "tool": "run_tests"},
        {"kind": "tool_call", "tool": "run_tests"},
        {"kind": "error", "content": "tests failed on import"},
        {"kind": "answer", "content": "Done."},
    ]
    note = reflect_on_run("Fix the tests", steps, "done")
    assert note is not None
    # Literal, not the constant: a mutant that empties the label must
    # fail here (startswith(REFLECTOR_LABEL) would be vacuous).
    assert note.startswith("Suggestion (not verified fact): ")
    assert "run_tests" in note
    assert "1 step(s) ended in error" in note
    # A clean run has nothing to change — no vacuous note.
    assert reflect_on_run("Add a greeting helper", _steps(), "done") is None


def test_stale_flag_needs_repeated_failure():
    assert not needs_review_from_outcomes([])
    assert not needs_review_from_outcomes(["error"])
    assert not needs_review_from_outcomes(["error", "error"])
    assert needs_review_from_outcomes(["error", "error", "error"])
    assert not needs_review_from_outcomes(["done", "error", "error"])
    assert needs_review_from_outcomes(["error", "cancelled", "error", "denied", "error"])
    # A success in the most recent 3 clears the flag.
    assert not needs_review_from_outcomes(["done", "error", "error", "error", "error"])


def test_guard_pure_check():
    never = check_consistency(configured_model="all-MiniLM-L6-v2", configured_version="1")
    assert never["status"] == "never_recorded"
    assert never["blocked"] is False
    ok = check_consistency(
        configured_model="all-MiniLM-L6-v2",
        configured_version="1",
        recorded_model="all-MiniLM-L6-v2",
        recorded_version="1",
    )
    assert ok["status"] == "ok"
    assert ok["blocked"] is False
    changed = check_consistency(
        configured_model="other-model",
        configured_version="2",
        recorded_model="all-MiniLM-L6-v2",
        recorded_version="1",
    )
    assert changed["status"] == "model_changed"
    assert changed["blocked"] is True
    assert "Re-embed" in changed["message"] or "re-embed" in changed["message"]


# ---------------------------------------------------------------------------
# Database setup (P3-11 pattern)
# ---------------------------------------------------------------------------


async def _setup_db_async(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p64-test.db")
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


async def _make_run_row(
    run_id: str,
    user_id: str = "user-a",
    title: str = "Add a greeting helper",
    status: str = "running",
) -> None:
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun

    async with AsyncSessionLocal() as db:
        db.add(
            AgentRun(
                id=run_id,
                user_id=user_id,
                kind="code-agent",
                title=title,
                model="mock::test",
                status=status,
                tokens=0,
                cost_usd=0.0,
                steps_json="[]",
                created_at=datetime.now(UTC),
            )
        )
        await db.commit()


async def _count(table) -> int:
    from backend.database import AsyncSessionLocal
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return len((await db.execute(select(table))).scalars().all())


# ---------------------------------------------------------------------------
# record_completed_run: only done contributes, reflector runs once
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_done_run_records_approach_and_summary_once(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    await _ensure_user()
    await _make_run_row("run-done")
    first = await record_completed_run(
        run_id="run-done", user_id="user-a", steps=_steps(), outcome_status="done"
    )
    assert first is not None
    assert first["already_recorded"] is False
    assert first["summary"]["summary_source"] == "extractive"
    assert len(first["summary"]["turn_summaries"]) == 2
    assert first["approach"]["source_run_id"] == "run-done"
    assert first["approach"]["goal"] == "Add a greeting helper"
    assert first["approach"]["reuse_count"] == 0
    assert first["approach"]["needs_review"] is False
    # A clean run has no reflector note.
    assert first["approach"]["reflector_note"] is None
    # Second call: idempotent — no second approach, no second note.
    second = await record_completed_run(
        run_id="run-done", user_id="user-a", steps=_steps(), outcome_status="done"
    )
    assert second["already_recorded"] is True
    assert await _count(run_memory.RunApproach) == 1
    assert await _count(run_memory.RunSummary) == 1


@pytest.mark.asyncio
async def test_failed_runs_contribute_no_approach(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    await _ensure_user()
    for run_id, outcome in (("run-err", "error"), ("run-can", "cancelled"), ("run-den", "denied")):
        await _make_run_row(run_id)
        assert (
            await record_completed_run(
                run_id=run_id, user_id="user-a", steps=_steps(), outcome_status=outcome
            )
            is None
        )
    assert await _count(run_memory.RunApproach) == 0
    assert await _count(run_memory.RunSummary) == 0


@pytest.mark.asyncio
async def test_reflector_note_stored_and_labelled(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    await _ensure_user()
    await _make_run_row("run-loopy", title="Fix the flaky tests")
    steps = [
        {"kind": "tool_call", "tool": "run_tests"},
        {"kind": "tool_call", "tool": "run_tests"},
        {"kind": "tool_call", "tool": "run_tests"},
        {"kind": "answer", "content": "Done. Tests pass now."},
    ]
    result = await record_completed_run(
        run_id="run-loopy", user_id="user-a", steps=steps, outcome_status="done"
    )
    assert result is not None
    note = result["approach"]["reflector_note"]
    # Literal, not the constant: a mutant that empties the label must
    # fail here (startswith(REFLECTOR_LABEL) would be vacuous).
    assert note is not None and note.startswith("Suggestion (not verified fact): ")
    assert result["approach"]["reflector_kind"] == "suggestion"
    assert result["summary"]["reflector_note"] == note


# ---------------------------------------------------------------------------
# Retrieval: similarity, source-run enforcement
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_retrieval_returns_similar_approach_with_source_run(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    await _ensure_user()
    await _make_run_row("run-greet", title="Add a greeting helper")
    await _make_run_row("run-other", title="Refactor the billing module")
    await record_completed_run(
        run_id="run-greet", user_id="user-a", steps=_steps(), outcome_status="done"
    )
    await record_completed_run(
        run_id="run-other",
        user_id="user-a",
        steps=[{"kind": "answer", "content": "Done."}],
        outcome_status="done",
    )
    found = await retrieve_approaches(
        user_id="user-a", goal="Add a greeting helper beside greet", embed_fn=_fake_embed
    )
    assert found["source"] == "embedding"
    assert len(found["approaches"]) == 1
    approach = found["approaches"][0]
    assert approach["goal"] == "Add a greeting helper"
    assert approach["source_run_id"] == "run-greet"
    assert approach["reflector_kind"] is None  # clean run: no note
    # Another owner's approaches are never returned.
    other = await retrieve_approaches(
        user_id="user-b", goal="Add a greeting helper beside greet", embed_fn=_fake_embed
    )
    assert other["approaches"] == []


@pytest.mark.asyncio
async def test_retrieval_falls_back_to_keywords_when_embeddings_fail(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    await _ensure_user()
    await _make_run_row("run-greet", title="Add a greeting helper")
    await record_completed_run(
        run_id="run-greet", user_id="user-a", steps=_steps(), outcome_status="done"
    )

    def _broken_embed(texts):
        raise RuntimeError("embedder down")

    found = await retrieve_approaches(
        user_id="user-a", goal="greeting helper", embed_fn=_broken_embed
    )
    assert found["source"] == "keyword"
    assert [a["source_run_id"] for a in found["approaches"]] == ["run-greet"]
    unrelated = await retrieve_approaches(
        user_id="user-a", goal="quantum chromodynamics", embed_fn=_broken_embed
    )
    assert unrelated["approaches"] == []


@pytest.mark.asyncio
async def test_approach_without_a_source_run_is_never_shown(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    await _ensure_user()
    await _make_run_row("run-greet", title="Add a greeting helper")
    await record_completed_run(
        run_id="run-greet", user_id="user-a", steps=_steps(), outcome_status="done"
    )
    # An orphan approach row (empty source run) + one whose source
    # run was deleted must both stay invisible.
    from backend.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        db.add(
            run_memory.RunApproach(
                id="appr-orphan",
                user_id="user-a",
                goal="Add a greeting helper",
                plan_summary="",
                what_worked="orphan",
                source_run_id="",
            )
        )
        await db.commit()
    found = await retrieve_approaches(
        user_id="user-a", goal="Add a greeting helper", embed_fn=_fake_embed
    )
    assert [a["id"] for a in found["approaches"]] == [
        a["id"] for a in found["approaches"] if a["id"] != "appr-orphan"
    ]
    assert all(a["source_run_id"] for a in found["approaches"])
    async with AsyncSessionLocal() as db:
        row = await db.get(run_memory.RunApproach, found["approaches"][0]["id"])
        assert row is not None
        from backend.models import AgentRun

        run = await db.get(AgentRun, "run-greet")
        await db.delete(run)
        await db.commit()
    gone = await retrieve_approaches(
        user_id="user-a", goal="Add a greeting helper", embed_fn=_fake_embed
    )
    assert gone["approaches"] == []


# ---------------------------------------------------------------------------
# Reuse lifecycle + stale flag
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reuse_lifecycle_flags_repeatedly_failing_approach(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    await _ensure_user()
    await _make_run_row("run-greet", title="Add a greeting helper")
    result = await record_completed_run(
        run_id="run-greet", user_id="user-a", steps=_steps(), outcome_status="done"
    )
    approach_id = result["approach"]["id"]
    # Unknown ids and other owners are refused.
    assert (
        await mark_approach_reused(approach_id="appr-nope", user_id="user-a", run_id="run-new")
        is False
    )
    assert (
        await mark_approach_reused(approach_id=approach_id, user_id="user-b", run_id="run-new")
        is False
    )
    # Three failing reuses: the approach is flagged for review.
    for i in range(3):
        run_id = f"run-reuse-{i}"
        assert (
            await mark_approach_reused(approach_id=approach_id, user_id="user-a", run_id=run_id)
            is True
        )
        # Marking the same run twice is still one reuse.
        assert (
            await mark_approach_reused(approach_id=approach_id, user_id="user-a", run_id=run_id)
            is True
        )
        await record_completed_run(
            run_id=run_id, user_id="user-a", steps=_steps(), outcome_status="error"
        )
    found = await retrieve_approaches(
        user_id="user-a", goal="Add a greeting helper", embed_fn=_fake_embed
    )
    assert len(found["approaches"]) == 1
    approach = found["approaches"][0]
    assert approach["reuse_count"] == 3
    assert approach["last_outcome"] == "error"
    assert approach["needs_review"] is True
    # A successful reuse clears the flag (last 3 are no longer all failures).
    assert (
        await mark_approach_reused(approach_id=approach_id, user_id="user-a", run_id="run-reuse-ok")
        is True
    )
    await record_completed_run(
        run_id="run-reuse-ok", user_id="user-a", steps=_steps(), outcome_status="done"
    )
    found = await retrieve_approaches(
        user_id="user-a", goal="Add a greeting helper", embed_fn=_fake_embed
    )
    assert found["approaches"][0]["reuse_count"] == 4
    assert found["approaches"][0]["last_outcome"] == "done"
    assert found["approaches"][0]["needs_review"] is False


# ---------------------------------------------------------------------------
# Embedding guard: record / change / clear (DB-backed)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_guard_blocks_on_model_change_until_reembed(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    status = await get_consistency_status()
    assert status["status"] == "never_recorded"
    assert status["blocked"] is False
    recorded = await record_reembed()
    assert recorded["status"] == "ok"
    # Simulate a model change by rewriting the recorded baseline.
    from backend.database import AsyncSessionLocal
    from backend.embedding_guard import EmbeddingConsistency

    async with AsyncSessionLocal() as db:
        row = await db.get(EmbeddingConsistency, "singleton")
        row.embedding_model = "some-other-model"
        await db.commit()
    changed = await get_consistency_status()
    assert changed["status"] == "model_changed"
    assert changed["blocked"] is True
    assert changed["recorded_model"] == "some-other-model"
    # Retrieval degrades to keyword matching and surfaces the warning.
    await _ensure_user()
    await _make_run_row("run-greet", title="Add a greeting helper")
    await record_completed_run(
        run_id="run-greet", user_id="user-a", steps=_steps(), outcome_status="done"
    )
    found = await retrieve_approaches(
        user_id="user-a", goal="greeting helper", embed_fn=_fake_embed
    )
    assert found["source"] == "keyword"
    assert found["embedding_warning"]
    assert "model_changed" in found["embedding_warning"] or "Re-embed" in found["embedding_warning"]
    assert len(found["approaches"]) == 1
    # Recording the re-embed clears the block.
    cleared = await record_reembed()
    assert cleared["status"] == "ok"
    assert cleared["blocked"] is False


# ---------------------------------------------------------------------------
# The finish_run seam (one call line)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_finish_run_seam_records_done_runs_only(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    await _ensure_user()
    from backend.run_history import RunOutcome, begin_run, finish_run

    run_id = await begin_run(user_id="user-a", kind="code-agent", title="Add a greeting helper")
    assert run_id is not None
    await finish_run(
        run_id=run_id, user_id="user-a", outcome=RunOutcome(status="done", steps=_steps())
    )
    memory = await get_run_memory(run_id=run_id, user_id="user-a")
    assert memory["summary"] is not None
    assert memory["approach"]["source_run_id"] == run_id
    run_id2 = await begin_run(user_id="user-a", kind="code-agent", title="Add a greeting helper")
    await finish_run(
        run_id=run_id2,
        user_id="user-a",
        outcome=RunOutcome(status="error", error="boom", steps=_steps()),
    )
    memory2 = await get_run_memory(run_id=run_id2, user_id="user-a")
    assert memory2["summary"] is None
    assert memory2["approach"] is None


# ---------------------------------------------------------------------------
# Routes via TestClient (P3-11 pattern)
# ---------------------------------------------------------------------------


def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p64-test.db")
    reset_engine_for_testing()
    engine = get_engine()

    async def _create_all():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app())


def _auth_headers(client, username="p64_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def test_routes_summary_approaches_reuse_guard(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    # A recorded run (via the seam path, driven directly) surfaces on
    # GET /runs/{id} and GET /runs/{id}/summary.
    user_id = asyncio.run(_user_id_async("p64_user"))
    assert user_id, "registered user not found"
    asyncio.run(_make_run_row("run-route", user_id=user_id, title="Add a greeting helper"))
    asyncio.run(
        record_completed_run(
            run_id="run-route", user_id=user_id, steps=_steps(), outcome_status="done"
        )
    )
    r = client.get("/api/runs/run-route", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["run_summary"] is not None
    assert body["run_summary"]["summary_source"] == "extractive"
    assert len(body["run_summary"]["turn_summaries"]) == 2
    assert body["approach"]["source_run_id"] == "run-route"
    r = client.get("/api/runs/run-route/summary", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["approach"]["source_run_id"] == "run-route"
    # Approaches lookup finds it by goal similarity.
    r = client.get(
        "/api/runs/approaches",
        params={"goal": "Add a greeting helper beside greet"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    found = r.json()
    assert [a["source_run_id"] for a in found["approaches"]] == ["run-route"]
    assert found["embedding_warning"] is None  # no model change recorded
    # Reuse: mark + unknown id 404.
    approach_id = found["approaches"][0]["id"]
    r = client.post(
        "/api/runs/run-next/reuse-approach", json={"approach_id": approach_id}, headers=headers
    )
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/runs/run-next/reuse-approach", json={"approach_id": "appr-nope"}, headers=headers
    )
    assert r.status_code == 404
    # Guard: never recorded -> record -> ok.
    r = client.get("/api/memory/embedding-consistency", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "never_recorded"
    r = client.post("/api/memory/embedding-reembed", json={}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ok"
    assert r.json()["blocked"] is False


async def _user_id_async(username="p64_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(User).where(User.username == username))).scalars().first()
        return row.id if row else ""
