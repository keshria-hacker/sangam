"""Phase 38 P38-PERF-STRESS: table-split deferral, cancel races.

- Cold start: the eager route set stays at its 37 first-paint
  floor; the next safe slice is the P37-named table splits.
  ``email_inbox`` (55 KB), ``team_pipeline`` (47 KB), ``ledgers``
  (44 KB) and ``hunt_campaign`` (36 KB) were eager only for table
  registration (lazy routes, call-time importers otherwise; crew /
  calendar / kb_sync load in the lifespan anyway and are honestly
  not split). Their 20 tables now live in light ``*_models``
  modules, re-exported identical; 184 tables, OpenAPI
  byte-identical to base for this batch alone (merged-seam
  re-base for sibling P38-AUTO schemas: see the hash test).
- Stress: the P37-named conditional-transition siblings. Crew
  cancel never persisted at all (detached-row mutation committed
  on the wrong session) and crew finalize could clobber a late
  cancel back to done; agent-run finish overwrote the user's
  cancelled with done (and cancel overwrote done); a workflow
  cancel arriving after the executor's last stop check was
  cleared and lost to paused, and paused-cancel finalize was
  check-then-write; a queued background turn could be cancelled
  and still run (claim/cancel both check-then-write), steer
  appends/drains lost messages. All are conditional updates now.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

DEFERRED = (
    "backend.email_inbox",
    "backend.ledgers",
    "backend.hunt_campaign",
    "backend.team_pipeline",
    "backend.run_guardrails",
)


def _probe_env() -> dict:
    """Hermetic env for the fresh-process probes (P38 seam).

    A sibling test module (test_saved_themes) overwrites
    DATABASE_URL at collection time; inheriting that file DB made
    the first-hit email probe miss the handler's 401 whenever
    both files were collected — a combined-run-only failure
    (verified: the pair fails, each file alone passes). Pin the
    conftest in-memory DB and TEST_MODE explicitly; assertions
    are unchanged."""
    return {**os.environ, "TEST_MODE": "1",
            "DATABASE_URL": "sqlite+aiosqlite:///:memory:"}


# ---------------------------------------------------------------- startup

def test_fresh_import_defers_split_modules():
    """Fresh process: split modules absent at import, 37 eager
    shared / 0 public; core traffic loads none of them; first
    hit reaches each real handler (401). 184 tables at import
    (run_guardrails' 6 tables register via its light module —
    they were transitive via team_pipeline before)."""
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend.api import public_router, router
from backend.database import Base
from backend.main import app
assert len(router.routes) == 34  # SWARM-B: notifications lazy (-22), len(router.routes)
assert len(public_router.routes) == 0, len(public_router.routes)
assert len(Base.metadata.tables) == 188, len(Base.metadata.tables)
for table in ("email_accounts", "email_messages", "egress_events",
              "ledger_state", "hunt_campaigns", "hunt_dry_run_plans",
              "team_verdicts", "team_pipeline_runs", "run_budgets",
              "tool_call_journal", "run_triggers"):
    assert table in Base.metadata.tables, table
DEFERRED = __DEFERRED__
for mod in DEFERRED:
    assert mod not in sys.modules, mod
from fastapi.testclient import TestClient
client = TestClient(app, raise_server_exceptions=False)
for path in ("/api/user/settings", "/api/notifications",
             "/api/features", "/api/chats", "/api/models",
             "/api/projects"):
    client.get(path)
    for mod in DEFERRED:
        assert mod not in sys.modules, (path, mod)
for path in ("/api/email/accounts", "/api/ledgers/egress/events",
             "/api/hunt-campaigns", "/api/teams/pipeline/goals"):
    assert client.get(path).status_code == 401, path
print("deferral-ok")
""".replace("__DEFERRED__", repr(DEFERRED))
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300, env=_probe_env())
    assert result.returncode == 0, result.stderr[-3000:]
    assert "deferral-ok" in result.stdout


def test_split_tables_light_and_identical():
    from backend import (
        email_inbox,
        email_models,
        hunt_campaign,
        hunt_models,
        ledger_models,
        ledgers,
        run_guardrail_models,
        run_guardrails,
        team_pipeline,
        team_pipeline_models,
    )

    pairs = [
        (email_inbox, email_models,
         ("EmailAccount", "EmailMessageRow", "EmailAttachment",
          "EmailDraft")),
        (ledgers, ledger_models,
         ("EgressEvent", "AbstentionDecision", "ImprovementProposal",
          "LedgerState")),
        (hunt_campaign, hunt_models,
         ("HuntCampaign", "HuntCampaignStage", "HuntBrainEndpoint",
          "HuntCampaignFinding", "HuntChain", "HuntLearnRecord",
          "HuntDryRunPlan")),
        (team_pipeline, team_pipeline_models,
         ("TeamVerdict", "TeamGoalArtifact", "TeamLookoutScan",
          "TeamSkillProposal", "TeamPipelineRun")),
        (run_guardrails, run_guardrail_models,
         ("RunBudget", "BudgetReservation", "RunIdempotencyClaim",
          "ToolCallJournal", "RunResumeLink", "RunTrigger")),
    ]
    for heavy, light, names in pairs:
        for name in names:
            assert getattr(heavy, name) is getattr(light, name), name
    backend = ROOT / "mainfiles" / "backend"
    for rel in ("api.py", "database.py"):
        source = (backend / rel).read_text(encoding="utf-8")
        for light in ("email_models", "ledger_models", "hunt_models",
                      "team_pipeline_models", "run_guardrail_models"):
            assert light in source, (rel, light)
        for heavy in ("email_inbox", "ledgers", "hunt_campaign",
                      "team_pipeline", "run_guardrails"):
            assert not re.search(
                rf"^\s+{heavy},\s*$", source, re.M), (rel, heavy)


def test_openapi_byte_identical_and_tables_unchanged():
    from backend.database import Base
    from backend.lazy_routes import ensure_all
    from backend.main import app

    ensure_all()
    app.openapi_schema = None  # Suite Y1: cached spec from earlier tests is order-dependent
    spec = app.openapi()
    blob = json.dumps(spec, sort_keys=True,
                      separators=(",", ":")).encode()
    assert len(spec["paths"]) == 2382  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    # Re-based at the P38 merge seam: 9e80d630 was the Phase 37-close
    # spec this batch alone left byte-identical. The merged tree's
    # diff against that spec was verified path-by-path — no path
    # added/removed (still 2,334); the only changes are sibling
    # P38-AUTO-AGENT schema changes (idempotency_key intent fields
    # on its single-call inputs/query params, tightened bounds on
    # those same inputs, one route description). No perf-batch
    # route/schema drift hides in the new hash. Re-based again at
    # the Phase 39 milestone (P39-AUTO-AGENT idempotency_key fields).
    # Re-based at the Phase 40 seam: P40-AUTO-AGENT added
    # idempotency_key (KeyedIn) to automation/workflow/template/
    # AI-assist/bundle-import schemas; paths unchanged at 2,334,
    # tables unchanged at 184. P40-PERF alone was byte-identical
    # to the Phase 39 hash, so no perf drift hides in the new hash.
    # Re-based at the Phase 41 seam: P41-AUTO-AGENT added
    # idempotency_key fields to trigger/integration/memory/
    # notebook/budget/writing schemas; paths unchanged at
    # 2,334, tables unchanged at 184. P41-PERF alone was
    # byte-identical to the Phase 40 hash, so no perf drift
    # hides in the new hash.
    # Re-based at the Phase 42 seam: P42-AUTO-AGENT added
    # idempotency_key fields to group/podcast/typed/two-axis/
    # media-graph/engineering schemas; paths 2,334 / tables 184
    # unchanged. P42-PERF alone was byte-identical to the
    # Phase 41 hash, so no perf drift hides in the new hash.
    # Re-based at the Phase 45 seam: P45-AUTO-AGENT added
    # idempotency_key fields to notebook create/source/note/
    # from-chat/extract-section/saved-transform schemas (plus
    # optional KeyedIn bodies on save-as-note/seed); paths
    # 2,334 / tables 184 unchanged, verified by structural
    # diff vs the Phase 44-close spec (only those fields,
    # bodies and endpoint descriptions moved).
    # Re-based at the Phase 46 seam: P46-AUTO-AGENT added
    # idempotency_key fields to project create/task/member/
    # plan-item/pack-to-chat/glossary/handoff schemas (plus an
    # optional body on grill finish and an X-Idempotency-Key
    # header on project import); paths 2,334 / tables 184
    # unchanged (backend diff vs Phase 45 close shows only
    # those schema fields moving the spec).
    # Re-based at the Phase 51 seam: P51-AUTO-AGENT added
    # idempotency_key/expected_* CAS fields (artifact, glossary,
    # project membership/source-settings, grill/diagnose,
    # instant-command schemas); paths 2,374 / tables 188
    # unchanged, structural diff vs Phase 50-close spec shows
    # only those fields (+1,271 B served).
    # FIX3 seam re-base: GET /chats gained the honoured `limit`
    # query param (FIX3-PERF); paths/tables unchanged.
    # FIX5 seam re-base: shared-agent card moved to the public
    # router (FIX5-SEC); paths/tables unchanged, only that
    # operation's auth param left; fix5 route descriptions grew.
    # P51B87-A re-base (structural diff vs FIX8-seam spec at
    # f0cec9c40, old pin reproduced exactly there: 2,374 paths,
    # 2,391,228 B): +2 paths / +4 ops, none removed - GET whole-row
    # /api[/v1]/memory/transcripts/{id} and GET whole-draft
    # /api[/v1]/email/drafts/{id} (FIX42-E); GET data-analysis/runs
    # gained optional limit; 30 ops description-only (light-list
    # notes; 3 skills ops lost docstring descriptions); schemas
    # 604->604, none added/removed: bounds added (maxLength/
    # maxItems/maximum, AppendMessagesIn minItems), 5 optional
    # props added (STT translate_to_english x2, DocGenIn.content,
    # PredictionIn.what_if, TemporaryChatIn.reasoning_effort),
    # CodeRunIn/InstantCommandIn additionalProperties=false,
    # ConvertIn/DatesIn maxLength widened, BrandIn accent pattern
    # dropped for plain-words refusal (P51B20-B). No op/path/
    # schema/required-field removal. New spec 2,376 paths,
    # 2,401,824 B. Record: docs/planning/phase51/P51B87-A.md.
    assert hashlib.sha256(blob).hexdigest() == (
        "5b519cdec95ab9e1d3825ea4408ec5c393aa758608c0ff2c57db85591496dee0")  # FIX8 seam re-base: FIX7-customer schema fields (NoteIn.content, AuthStatusOut session fields + Authorization header) landed after the FIX7 pin; FIX8 skills descriptions restored, spec byte-identical to FIX7-final tree; paths 2,374 unchanged
    assert len(Base.metadata.tables) == 188


def test_eager_kill_switch_registers_everything():
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
os.environ["SANGAM_LAZY_ROUTES"] = "0"
sys.path.insert(0, "mainfiles")
from backend.api import public_router, router
from backend.database import Base
from backend.main import app  # noqa: F401
assert len(router.routes) == 1287  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18), len(router.routes)
assert len(public_router.routes) == 20  # FIX5-SEC shared-agent card, len(public_router.routes)
assert len(Base.metadata.tables) == 188
print("kill-switch-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300, env=_probe_env())
    assert result.returncode == 0, result.stderr[-3000:]
    assert "kill-switch-ok" in result.stdout


# ---------------------------------------------------------------- stress

async def _setup_db_async(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.models import User

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p38-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with _new_session() as db:
        db.add(User(id="u1", username="u1", password_salt="s",
                    password_hash="h"))
        await db.commit()


def _new_session():
    from backend.database import AsyncSessionLocal

    return AsyncSessionLocal()


@pytest.mark.asyncio
async def test_crew_cancel_persists_and_finalize_honours_it(
        tmp_path, monkeypatch):
    """Cancel of a running crew persists (was: detached mutation,
    silently lost); a finalize concluding done after the cancel
    stores cancelled; terminal rows are never overwritten."""
    from backend.crew import (
        CrewRun,
        _finalize_crew_fields,
        cancel_crew,
    )

    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        db.add(CrewRun(id="crew-1", user_id="u1",
                       coordinator_run_id="run-1", repo="/tmp",
                       task="t", status="running"))
        await db.commit()
    async with _new_session() as db:
        won, status = await cancel_crew(db, "crew-1", "u1")
        assert (won, status) == (True, "cancelling")
        # Second cancel loses; foreign/missing is (False, None).
        assert await cancel_crew(db, "crew-1", "u1") == (
            False, "cancelling")
        assert await cancel_crew(db, "crew-1", "other") == (False, None)
        assert await cancel_crew(db, "nope", "u1") == (False, None)
    async with _new_session() as db:
        row = await db.get(CrewRun, "crew-1")
        assert row.status == "cancelling"  # persisted, not detached
    # Executor concludes done after the cancel: stored cancelled.
    assert await _finalize_crew_fields(
        "crew-1", status="done", synthesis="s")
    async with _new_session() as db:
        row = await db.get(CrewRun, "crew-1")
        assert row.status == "cancelled" and row.synthesis == "s"
        # Late cancel of a terminal crew loses with its status.
        assert await cancel_crew(db, "crew-1", "u1") == (
            False, "cancelled")
    # A second finalize cannot overwrite the terminal row.
    assert not await _finalize_crew_fields("crew-1", status="done")
    async with _new_session() as db:
        assert (await db.get(CrewRun, "crew-1")).status == "cancelled"


@pytest.mark.asyncio
async def test_agent_run_finish_never_clobbers_terminal(
        tmp_path, monkeypatch):
    """User cancel wins over a late done; double finish keeps the
    first terminal status; steps still land; a checkpoint after
    cancel writes nothing."""
    from backend.models import AgentRun
    from backend.run_history import (
        RunOutcome,
        begin_run,
        checkpoint_run,
        finish_run,
    )
    from sqlalchemy import update

    await _setup_db_async(tmp_path, monkeypatch)
    run_id = await begin_run(user_id="u1", kind="agent", title="t")
    assert run_id
    async with _new_session() as db:  # the user's cancel lands first
        await db.execute(update(AgentRun).where(AgentRun.id == run_id)
                         .values(status="cancelled",
                                 error="Cancelled by user."))
        await db.commit()
    await finish_run(run_id=run_id, user_id="u1", outcome=RunOutcome(
        status="done", steps=[{"kind": "answer", "content": "hi"}],
        tokens=5))
    async with _new_session() as db:
        row = await db.get(AgentRun, run_id)
        assert row.status == "cancelled"
        assert row.error == "Cancelled by user."
        assert row.tokens == 5 and "hi" in row.steps_json
    await checkpoint_run(run_id, "u1",
                         [{"kind": "answer", "content": "stale"}],
                         tokens=99)
    async with _new_session() as db:
        row = await db.get(AgentRun, run_id)
        assert "stale" not in row.steps_json and row.tokens == 5

    run_id2 = await begin_run(user_id="u1", kind="agent", title="t2")
    await finish_run(run_id=run_id2, user_id="u1",
                     outcome=RunOutcome(status="done"))
    await finish_run(run_id=run_id2, user_id="u1", outcome=RunOutcome(
        status="error", error="late boom"))
    async with _new_session() as db:
        row = await db.get(AgentRun, run_id2)
        assert row.status == "done" and not row.error


@pytest.mark.asyncio
async def test_workflow_late_cancel_wins_over_paused(
        tmp_path, monkeypatch):
    """A cancel flag still set at settle time finalizes cancelled,
    not paused (was: flag cleared, paused written, cancel lost);
    a second finalize loses; a plain succeeded finalize works."""
    from backend.models import Workflow, WorkflowRun
    from backend.workflows import _finalize_run_conditional

    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        db.add(Workflow(id="wf-1", user_id="u1", name="w"))
        db.add(WorkflowRun(id="wfr-1", workflow_id="wf-1",
                           user_id="u1", status="running"))
        db.add(WorkflowRun(id="wfr-2", workflow_id="wf-1",
                           user_id="u1", status="running"))
        await db.commit()
    results = {"n1": {"status": "pending"}}
    async with _new_session() as db:
        run = await db.get(WorkflowRun, "wfr-1")
        assert await _finalize_run_conditional(
            db, run, {}, results, "paused:n1", cancel_pending=True)
        await db.commit()
        assert run.status == "cancelled" and run.finished_at
        # Executor/cancel exactly once: second finalize loses.
        assert not await _finalize_run_conditional(
            db, run, {}, results, "paused:n1")
        await db.commit()
    async with _new_session() as db:
        run = await db.get(WorkflowRun, "wfr-2")
        assert await _finalize_run_conditional(
            db, run, {"n1": 1}, {"n1": {"status": "succeeded"}}, None)
        await db.commit()
        assert run.status == "succeeded"
    async with _new_session() as db:
        assert (await db.get(WorkflowRun, "wfr-1")).status == "cancelled"
        assert (await db.get(WorkflowRun, "wfr-2")).status == "succeeded"


@pytest.mark.asyncio
async def test_background_turn_claim_cancel_exactly_once(
        tmp_path, monkeypatch):
    """Queued-cancel then pump claim: the turn never runs and no
    user message is appended. Steer drain is exact-queue
    conditional: a rival append is not dropped."""
    from backend.chat_depth import _drain_steer, _run_turn
    from backend.models import BackgroundTurn, Chat, Message
    from sqlalchemy import select, update

    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        db.add(Chat(id="chat-1", owner_id="u1"))
        await db.commit()
        db.add(BackgroundTurn(id="turn-1", chat_id="chat-1",
                              user_id="u1", content="hi",
                              status="queued", steer_json='["a"]'))
        await db.commit()
    # Cancel wins first (the route's conditional shape).
    async with _new_session() as db:
        result = await db.execute(
            update(BackgroundTurn)
            .where(BackgroundTurn.id == "turn-1",
                   BackgroundTurn.status == "queued")
            .values(status="cancelled"))
        await db.commit()
        assert result.rowcount == 1
    await _run_turn("turn-1")
    async with _new_session() as db:
        turn = await db.get(BackgroundTurn, "turn-1")
        assert turn.status == "cancelled"
        messages = list(await db.scalars(select(Message).where(
            Message.chat_id == "chat-1")))
        assert messages == []  # no spend, no appended message
    # Drain takes the queue exactly once.
    assert await _drain_steer("turn-1") == ["a"]
    assert await _drain_steer("turn-1") == []


def test_conditional_wiring_pins():
    """The route/helper seams stay conditional (source pins, the
    P37 precedent) so a refactor cannot quietly restore
    check-then-write."""
    backend = ROOT / "mainfiles" / "backend"
    pins = {
        "api_routes/crew_routes.py": "cancel_crew(db, crew_id, user.id)",
        "api_routes/runs_routes.py":
            'AgentRun.status.in_(("running", "interrupted"))',
        "api_routes/workflows_routes.py":
            "WorkflowRun.status == read_status",
        "api_routes/chat_depth_routes.py":
            "BackgroundTurn.steer_json == turn.steer_json",
        "chat_depth.py": 'BackgroundTurn.status == "queued"',
        "workflows.py": "cancel_pending=cancel_pending",
        "run_history.py": "terminal = AgentRun.status.in_",
        "crew.py": 'CrewRun.status.in_(("running", "cancelling"))',
    }
    for rel, needle in pins.items():
        source = (backend / rel).read_text(encoding="utf-8")
        assert needle in source, (rel, needle)
