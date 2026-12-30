"""FIX30-B hunt — backend reliability/security.

Defect groups fixed:

1. Orphan approval owner-scope: a durable AgentApproval with no
   run_id (unattributable — the pending list and the always/answer
   doors already 404 it) could be decided by ANY signed-in account
   through /approvals/{id}/decide, transitioning the durable row
   even when the live gate belonged to another account. Now a
   no-run row is decidable only while its live gate is owned by
   the caller. DecideIn reason/edited_instruction were also
   unbounded (an 8 MiB reason stored verbatim).
2. Code-graph payload cache: single-flight lock eviction deleted
   locks with queued waiters (the artifact-kv/settings precedent
   checks ``_waiters``; this copy did not), so a second lock for
   the same key could compute concurrently and the cache byte
   accounting double-counted the overwritten entry.
3. Agent-runtime in-memory bounds: SteeringQueue capped message
   COUNT (100) but not size (100 x 8 MiB retained per queue, 512
   queues); abort reason unbounded; BranchStore.resume prepended
   the whole parent summary each time (summary grew ~2k per
   resume, unbounded); compact() retained 200 file names of
   unbounded length per branch (256 branches).
4. Email sync/search ``limit``: raw-dict int() conversion caught
   only ValueError — a list/dict limit (TypeError) or 1e999
   (OverflowError) 500'd instead of the plain 422.
5. Media pipeline validation: nested budget_cap_usd accepted
   inf/nan/bool (top-level cap is finite-checked; the nested one
   was not — an inf cap never fires and persists as invalid
   JSON), max_revisions accepted bool, and stage input n/seed
   bad shapes crashed the worker job instead of a 422 at create.
6. Huge list offsets: offset=10**23 overflowed SQLite INTEGER
   binding (500) on every list route that does not go through
   PaginationParams (which clamps at 100M since FIX3). Clamped
   the same way everywhere; memory search also fed the huge
   offset into recall top_k.
7. Polish apply: O(n^2) overlap scan + O(n x text) rebuild on an
   unbounded accepted list, and a zero-length insertion sharing
   a replacement's offset corrupted the text order-dependently
   (insertion eaten, span tail left behind).
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

USER = SimpleNamespace(id="u1")
HUGE = 10**23


def _db():
    import backend.agent_approval_models  # noqa: F401
    import backend.api_routes.memory_research_routes  # noqa: F401
    import backend.api_routes.notebooks_routes  # noqa: F401
    import backend.crew_models  # noqa: F401
    import backend.email_models  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.life_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_note_models  # noqa: F401
    from backend.database import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    return async_sessionmaker(engine, class_=AsyncSession,
                              expire_on_commit=False)


# ---------------------------------------------------------------- 1 approval
def test_orphan_approval_not_decidable_by_other_account():
    from backend.agent_approval_models import AgentApproval
    from backend.api_routes.run_guardrails_routes import DecideIn, decide_approval
    from backend.code_agent import create_approval_gate

    maker = _db()

    async def run():
        async with maker() as db:
            db.add(AgentApproval(id="appr-orphan", run_id=None,
                                 tool="write_file", status="pending"))
            await db.commit()
        # Live gate belongs to u1; u2 must get the uniform 404 and
        # the durable row must stay pending.
        create_approval_gate("appr-orphan", owner_id="u1")
        async with maker() as db:
            with pytest.raises(HTTPException) as exc:
                await decide_approval(
                    "appr-orphan", DecideIn(approved=True), db=db,
                    user=SimpleNamespace(id="u2"))
            assert exc.value.status_code == 404
            row = await db.get(AgentApproval, "appr-orphan")
            assert row.status == "pending"
        # The gate owner can still decide it (live chat flow).
        async with maker() as db:
            out = await decide_approval(
                "appr-orphan", DecideIn(approved=True), db=db, user=USER)
            assert out["status"] == "approved"
            assert out["live_run_woken"] is True
        # No live gate + no run: unattributable, 404 for everyone.
        async with maker() as db:
            db.add(AgentApproval(id="appr-dead", run_id=None,
                                 tool="write_file", status="pending"))
            await db.commit()
        async with maker() as db:
            with pytest.raises(HTTPException) as exc:
                await decide_approval(
                    "appr-dead", DecideIn(approved=True), db=db, user=USER)
            assert exc.value.status_code == 404

    asyncio.run(run())


def test_decide_payload_bounds():
    from backend.api_routes.run_guardrails_routes import DecideIn
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        DecideIn(approved=True, reason="x" * 5000)
    with pytest.raises(ValidationError):
        DecideIn(approved=True, edited_instruction="x" * 20000)


# ------------------------------------------------------- 2 code-graph cache
def test_payload_lock_eviction_keeps_waiter_lock():
    from backend.api_routes import code_graph_routes as cg

    async def run():
        cg._payload_cache.clear()
        cg._payload_locks.clear()
        cg._payload_cache_bytes = 0
        request = SimpleNamespace(headers={})

        async def _instant(value):
            return value

        # A lock with a queued waiter: holder releases, waiter is
        # woken but has not run yet — locked() reads False in this
        # window, which is exactly when eviction must not delete it
        # (a fresh request for that key would mint a second lock
        # and compute concurrently with the waiter).
        waiter_lock = asyncio.Lock()
        await waiter_lock.acquire()
        cg._payload_locks[("waited",)] = waiter_lock
        waiter = asyncio.create_task(waiter_lock.acquire())
        await asyncio.sleep(0.05)  # waiter queues
        waiter_lock.release()  # waiter woken, not yet scheduled
        for i in range(70):
            cg._payload_locks[(f"idle-{i}",)] = asyncio.Lock()
        # Eviction runs synchronously at the head of this call,
        # before any await yields to the waiter.
        await cg._cached_conditional(
            request, ("fresh",), lambda: _instant({"fresh": 1}))
        assert cg._payload_locks.get(("waited",)) is waiter_lock
        await waiter
        waiter_lock.release()

        # Byte accounting: a concurrent compute landing the same
        # key first must not double-count the overwritten entry.
        async def produce_racing():
            cg._payload_cache[("race",)] = b"{}"
            cg._payload_cache_bytes += 2
            return {"ok": True}

        await cg._cached_conditional(request, ("race",), produce_racing)
        assert cg._payload_cache_bytes == sum(
            len(v) for v in cg._payload_cache.values())

    asyncio.run(run())


# ------------------------------------------------- 3 steering / branch bounds
def test_steering_message_and_abort_reason_bounded():
    from backend.agent_runtime.loop import SteeringQueue

    queue = SteeringQueue()
    with pytest.raises(ValueError):
        queue.steer("x" * 100_000)
    assert queue.steer("x" * 8000)["queued"] == 1
    queue.abort("y" * 100_000)
    assert len(queue.abort_reason) <= 500


def test_branch_resume_summary_and_file_names_bounded():
    from backend.agent_runtime.loop import BranchStore, compact

    summary = compact(
        [{"role": "user", "content": "task"}],
        read_files=["/tmp/" + "a" * 100_000],
        modified_files=["b" * 100_000])
    assert all(len(name) <= 512 for name in summary.read_files)
    assert all(len(name) <= 512 for name in summary.modified_files)

    store = BranchStore()
    store.save(summary, owner_id="u1")
    current = summary
    for _ in range(30):
        current = store.resume(
            current.branch_id,
            new_messages=[{"role": "user", "content": "more " * 200}],
            owner_id="u1", filter_owner=True)
        assert len(current.summary) <= 4000


# ---------------------------------------------------------------- 4 email limit
def test_email_limit_bad_shapes_are_422_not_500():
    from backend.api_routes.email_routes import _limit_or_422

    assert _limit_or_422({}) == 100
    assert _limit_or_422({"limit": 5}) == 5
    for bad in ({"limit": "7"}, {"limit": [1]}, {"limit": {"a": 1}},
                {"limit": float("inf")}, {"limit": "abc"},
                {"limit": True}):
        with pytest.raises(HTTPException) as exc:
            _limit_or_422(bad)
        assert exc.value.status_code == 422


# ---------------------------------------------------------- 5 pipeline validate
def test_pipeline_budget_and_stage_input_validation():
    from backend.media_pipeline.stages import validate_pipeline

    def pipe(**stage_kw):
        stage = {"name": "a", "action": "image"}
        stage.update(stage_kw)
        return {"stages": [stage]}

    assert validate_pipeline(pipe()) == []
    assert validate_pipeline(pipe(input={"n": 2})) == []
    # inf/nan/bool budget caps (top-level and per-stage)
    for bad in (float("inf"), float("nan"), True):
        assert validate_pipeline(
            {"stages": [{"name": "a", "action": "image"}],
             "budget_cap_usd": bad}), bad
        assert validate_pipeline(pipe(budget_cap_usd=bad)), bad
    # bool max_revisions is not an int revision count
    assert validate_pipeline(pipe(max_revisions=True))
    # stage input n/seed bad shapes refuse at validation, not in worker
    for bad_input in ({"n": "abc"}, {"n": [1]}, {"n": float("inf")},
                      {"n": 0}, {"n": 99}, {"n": True},
                      {"seed": "x"}, {"seed": [1]}):
        assert validate_pipeline(pipe(input=bad_input)), bad_input
    assert validate_pipeline(
        {"stages": [{"name": "a", "action": "audiobook_plan",
                     "input": {"seed": 3}}]}) == []


# ---------------------------------------------------------------- 6 huge offset
def test_huge_offset_clamped_on_list_routes():
    from backend.api_routes.crew_routes import list_crew_runs
    from backend.api_routes.deferred_routes import list_notes
    from backend.api_routes.email_routes import (
        list_email_drafts,
        list_email_messages,
    )
    from backend.api_routes.goals_routes import list_goals
    from backend.api_routes.life_routes import list_life_entries
    from backend.api_routes.memory_research_routes import list_research_jobs
    from backend.api_routes.notebooks_routes import list_all_notes

    from tests.route_request import empty_request

    maker = _db()

    async def run():
        async with maker() as db:
            assert (await list_notes(offset=HUGE, db=db, user=USER))["notes"] == []
            assert (await list_email_drafts(
                empty_request(), offset=HUGE, db=db, user=USER))["drafts"] == []
            assert (await list_email_messages(
                empty_request(), offset=HUGE, db=db, user=USER))["messages"] == []
            assert (await list_crew_runs(
                offset=HUGE, db=db, user=USER))["crews"] == []
            assert (await list_goals(empty_request(), q="", offset=HUGE, db=db, user=USER))["goals"] == []
            assert (await list_life_entries(
                empty_request(), offset=HUGE, db=db, user=USER))["entries"] == []
            assert (await list_research_jobs(
                offset=HUGE, db=db, user=USER))["jobs"] == []
            assert (await list_all_notes(
                q=None, limit=100, offset=HUGE, db=db, user=USER))["notes"] == []

    asyncio.run(run())


# ---------------------------------------------------------------- 7 polish apply
def test_polish_apply_zero_length_insertion_at_replacement_offset():
    from backend.writing_polish import apply_polish_fixes

    decisions = [
        {"rule": "ins", "offset": 0, "length": 0, "quote": "",
         "replacement": "Y"},
        {"rule": "rep", "offset": 0, "length": 2, "quote": "ab",
         "replacement": "X"},
    ]
    for ordered in (decisions, list(reversed(decisions))):
        out, applied, skipped = apply_polish_fixes("abcd", ordered)
        assert out == "YXcd", ordered
        assert len(applied) == 2 and skipped == []


def test_polish_apply_many_decisions_stays_fast_and_exact():
    import time

    from backend.writing_polish import apply_polish_fixes

    text = "a " * 20000
    decisions = [
        {"rule": "r", "offset": 2 * i, "length": 1, "quote": "a",
         "replacement": "b"}
        for i in range(20000)
    ]
    start = time.monotonic()
    out, applied, skipped = apply_polish_fixes(text, decisions)
    elapsed = time.monotonic() - start
    assert out == "b " * 20000
    assert len(applied) == 20000 and skipped == []
    assert elapsed < 5, f"apply took {elapsed:.1f}s (quadratic?)"


def test_polish_apply_overlap_semantics_kept():
    from backend.writing_polish import apply_polish_fixes

    # Overlapping: later offset wins, earlier is skipped.
    out, applied, skipped = apply_polish_fixes("abcdef", [
        {"rule": "early", "offset": 0, "length": 4, "quote": "abcd",
         "replacement": "X"},
        {"rule": "late", "offset": 2, "length": 2, "quote": "cd",
         "replacement": "Y"},
    ])
    assert out == "abYef"
    assert [a["rule"] for a in applied] == ["late"]
    assert skipped[0]["rule"] == "early"
    # Zero-length strictly inside a span blocks that span.
    out, applied, skipped = apply_polish_fixes("abcd", [
        {"rule": "rep", "offset": 0, "length": 4, "quote": "abcd",
         "replacement": "X"},
        {"rule": "ins", "offset": 2, "length": 0, "quote": "",
         "replacement": "Y"},
    ])
    assert out == "abYcd"
    assert [a["rule"] for a in applied] == ["ins"]
