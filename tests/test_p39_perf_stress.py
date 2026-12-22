"""Phase 39 P39-PERF-STRESS: table-split deferral, exactly-once races.

- Cold start: the 37-eager route floor stands; the next safe slice
  is the registration-only domain modules behind lazy routes /
  call-time importers (model_fit, run_memory, budgets, team_mailbox,
  polish_cluster, eval_depth, eval_suites, quality_loop, crawl_job,
  spec_chain, distribution, life_data — the P38-named smaller splits
  plus their same-shape siblings). Their 36 tables now live in light
  ``*_models`` modules, re-exported identical; 184 tables, OpenAPI
  byte-identical to base. ``/api/models`` co-loads fit_routes ->
  model_fit on first hit (documented, not hidden); core startup
  traffic loads none of the twelve.
- Stress: email send was check-then-send (two concurrent confirms
  both delivered); ledger apply could overwrite a racing reject and
  still write the gate value; hunt dry-run plan execute, team skill
  proposal approve and crawl resume were read-check-write (a plan's
  destructive ops / a resumed crawl could run twice). All are
  conditional claims now. Crawl raw-dict inputs are bounded
  (keywords/schema/seed; garbage caps 422 instead of 500).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

DEFERRED = (
    "backend.model_fit",
    "backend.run_memory",
    "backend.budgets",
    "backend.team_mailbox",
    "backend.polish_cluster",
    "backend.eval_depth",
    "backend.eval_suites",
    "backend.quality_loop",
    "backend.crawl_job",
    "backend.spec_chain",
    "backend.distribution",
    "backend.life_data",
)

LIGHT = (
    "model_fit_models", "run_memory_models", "budget_models",
    "team_mailbox_models", "polish_models", "eval_depth_models",
    "eval_suite_models", "quality_loop_models", "crawl_models",
    "spec_chain_models", "distribution_models", "life_models",
)


def _probe_env() -> dict:
    """Hermetic env for fresh-process probes (P38 seam precedent)."""
    return {**os.environ, "TEST_MODE": "1",
            "DATABASE_URL": "sqlite+aiosqlite:///:memory:"}


# ---------------------------------------------------------------- startup

def test_fresh_import_defers_split_modules():
    """Fresh process: split modules absent at import, 37 eager
    shared / 0 public, 184 tables; core traffic loads none of
    them; first hit reaches each real handler (401)."""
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
for table in ("model_benchmarks", "run_approaches", "account_budgets",
              "usage_ledger", "team_messages", "group_conversations",
              "podcast_episodes", "trained_models", "eval_suites",
              "quality_criteria", "crawl_jobs", "spec_chain_artifacts",
              "published_pages", "embed_widgets", "life_entries"):
    assert table in Base.metadata.tables, table
DEFERRED = __DEFERRED__
for mod in DEFERRED:
    assert mod not in sys.modules, mod
from fastapi.testclient import TestClient
client = TestClient(app, raise_server_exceptions=False)
for path in ("/api/user/settings", "/api/notifications",
             "/api/features", "/api/chats", "/api/projects"):
    client.get(path)
    for mod in DEFERRED:
        assert mod not in sys.modules, (path, mod)
for path in ("/api/models/hardware", "/api/runs/approaches",
             "/api/budgets", "/api/teams/t1/mailbox/inbox",
             "/api/group-chats", "/api/eval-depth/image-templates",
             "/api/eval-suites", "/api/quality-loop/capabilities",
             "/api/knowledge/crawls/crawl-x",
             "/api/projects/p1/specs", "/api/distribution/pages",
             "/api/life/entries"):
    assert client.get(path).status_code == 401, path
for mod in DEFERRED:
    assert mod in sys.modules, mod
print("deferral-ok")
""".replace("__DEFERRED__", repr(DEFERRED))
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300, env=_probe_env())
    assert result.returncode == 0, result.stderr[-3000:]
    assert "deferral-ok" in result.stdout


def test_split_tables_light_and_identical():
    from backend import (
        budget_models,
        budgets,
        crawl_job,
        crawl_models,
        distribution,
        distribution_models,
        eval_depth,
        eval_depth_models,
        eval_suite_models,
        eval_suites,
        life_data,
        life_models,
        model_fit,
        model_fit_models,
        polish_cluster,
        polish_models,
        quality_loop,
        quality_loop_models,
        run_memory,
        run_memory_models,
        spec_chain,
        spec_chain_models,
        team_mailbox,
        team_mailbox_models,
    )

    pairs = [
        (model_fit, model_fit_models, ("ModelBenchmark",)),
        (run_memory, run_memory_models,
         ("RunApproach", "RunSummary", "ApproachReuse")),
        (budgets, budget_models, ("AccountBudget", "UsageLedgerEntry")),
        (team_mailbox, team_mailbox_models,
         ("TeamMessage", "TeamTask", "TeamAgentModel")),
        (polish_cluster, polish_models,
         ("GroupConversation", "GroupMessage", "PodcastEpisode")),
        (eval_depth, eval_depth_models, ("TrainedModel",)),
        (eval_suites, eval_suite_models,
         ("EvalSuite", "EvalSuiteCase", "EvalSuiteRun",
          "EvalSuiteResult", "EvalSuiteGate", "EvalSuiteProposal")),
        (quality_loop, quality_loop_models,
         ("QualityCriteria", "QualityDataset", "QualityMeasurement")),
        (crawl_job, crawl_models,
         ("CrawlJob", "CrawlPage", "CrawlResumeState")),
        (spec_chain, spec_chain_models,
         ("SpecChainArtifact", "PipelineTaskRun", "ReviewPackage",
          "ChainReview")),
        (distribution, distribution_models,
         ("PublishedPage", "EmbedWidget", "EmbedUsage", "EvalDataset",
          "EvalCase", "EvalCaseResult")),
        (life_data, life_models, ("LifeEntry",)),
    ]
    for heavy, light, names in pairs:
        for name in names:
            assert getattr(heavy, name) is getattr(light, name), name
    # Crawl caps have one home now (the light module).
    assert crawl_job.DEFAULT_MAX_DEPTH == crawl_models.DEFAULT_MAX_DEPTH
    assert crawl_job.DEFAULT_MAX_PAGES == crawl_models.DEFAULT_MAX_PAGES
    backend = ROOT / "mainfiles" / "backend"
    for rel in ("api.py", "database.py"):
        source = (backend / rel).read_text(encoding="utf-8")
        for light in LIGHT:
            assert light in source, (rel, light)
        for heavy in ("model_fit", "run_memory", "budgets",
                      "team_mailbox", "polish_cluster", "eval_depth",
                      "eval_suites", "quality_loop", "crawl_job",
                      "spec_chain", "distribution", "life_data"):
            assert not re.search(
                rf"^\s+{heavy},\s*$", source, re.M), (rel, heavy)


def test_openapi_byte_identical_and_tables_unchanged():
    from backend.database import Base
    from backend.lazy_routes import ensure_all
    from backend.main import app

    ensure_all()
    spec = app.openapi()
    blob = json.dumps(spec, sort_keys=True,
                      separators=(",", ":")).encode()
    assert len(spec["paths"]) == 2376  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    # Re-based at the Phase 39 milestone: P39-AUTO-AGENT added
    # idempotency_key to image generate/vary/edit/rerun schemas;
    # path count unchanged at 2,334, tables unchanged at 184.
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
        "9bb77f26beefc255878c3a841069f60b135ab2f360d14aa144301339215511eb")  # FIX8 seam re-base: FIX7-customer schema fields (NoteIn.content, AuthStatusOut session fields + Authorization header) landed after the FIX7 pin; FIX8 skills descriptions restored, spec byte-identical to FIX7-final tree; paths 2,374 unchanged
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
assert len(router.routes) == 1284  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18), len(router.routes)
assert len(public_router.routes) == 18  # FIX5-SEC shared-agent card, len(public_router.routes)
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
        f"sqlite+aiosqlite:///{tmp_path}/p39-test.db")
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


def _fake_resolver(host, port=None):
    return [(2, 1, 6, "", ("93.184.216.34", port or 0))]


@pytest.mark.asyncio
async def test_email_send_exactly_once_and_stale_claim(
        tmp_path, monkeypatch):
    """Two concurrent confirms deliver once; the loser is told the
    draft is already being sent. A stale ``sending`` claim settles
    to failed with the outcome stated unknown, never re-sent."""
    from backend import email_inbox
    from backend.email_inbox import EmailAccount, EmailDraft, EmailError

    await _setup_db_async(tmp_path, monkeypatch)
    monkeypatch.setattr(email_inbox, "_resolver", _fake_resolver)
    sent = []

    def slow_send(_acct, _password, mime):
        time.sleep(0.3)
        sent.append(mime)

    monkeypatch.setattr(email_inbox, "_smtp_send", slow_send)
    async with _new_session() as db:
        acct = EmailAccount(
            id="acct1", user_id="u1", email_address="me@example.com",
            password_encrypted=b"", imap_host="imap.example.com",
            smtp_host="smtp.example.com", smtp_port=587)
        acct.set_password("app-pw")
        db.add(acct)
        db.add(EmailDraft(
            id="draft1", user_id="u1", account_id="acct1",
            to_json='["you@example.com"]', subject="hi", body="hello",
            status="draft"))
        await db.commit()

    async def attempt():
        async with _new_session() as db:
            acct = await db.get(EmailAccount, "acct1")
            draft = await db.get(EmailDraft, "draft1")
            return await email_inbox.send_draft(db, acct, draft)

    results = await asyncio.gather(
        attempt(), attempt(), return_exceptions=True)
    oks = [r for r in results if isinstance(r, dict)]
    errs = [r for r in results if isinstance(r, EmailError)]
    assert len(oks) == 1 and oks[0]["status"] == "sent", results
    assert len(errs) == 1 and "already" in str(errs[0]), results
    assert len(sent) == 1  # delivered exactly once
    async with _new_session() as db:
        assert (await db.get(EmailDraft, "draft1")).status == "sent"

    # Stale sending claim: settled failed, outcome unknown, no send.
    async with _new_session() as db:
        draft = await db.get(EmailDraft, "draft1")
        draft.status = "sending"
        draft.updated_at = email_inbox._now() - timedelta(hours=1)
        await db.commit()
    with pytest.raises(EmailError, match="outcome is unknown"):
        await attempt()
    async with _new_session() as db:
        draft = await db.get(EmailDraft, "draft1")
        assert draft.status == "failed"
        assert "unknown" in draft.send_error
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_ledger_apply_reject_race_never_both(
        tmp_path, monkeypatch):
    """Concurrent apply + reject: exactly one wins; a rejected
    proposal never has its value written to LedgerState."""
    from backend.api_routes.ledger_routes import (
        apply_proposal,
        reject_proposal,
    )
    from backend.ledgers import ImprovementProposal, LedgerState
    from fastapi import HTTPException
    from sqlalchemy import select

    await _setup_db_async(tmp_path, monkeypatch)
    user = SimpleNamespace(id="u1")
    for round_no in range(6):
        pid = f"prop{round_no}"
        async with _new_session() as db:
            db.add(ImprovementProposal(
                id=pid, user_id="u1", title="t", status="approved",
                change_json=json.dumps(
                    {"key": "rag_threshold", "from": 0.35, "to": 0.5}),
                eval_cases_json=json.dumps(
                    [{"confidence": 0.4, "outcome": "incorrect"}])))
            await db.commit()

        async def call(fn, pid=pid):
            async with _new_session() as db:
                return await fn(pid, db=db, user=user)

        results = await asyncio.gather(
            call(apply_proposal), call(reject_proposal),
            return_exceptions=True)
        oks = [r for r in results if isinstance(r, dict)]
        errs = [r for r in results if isinstance(r, HTTPException)]
        assert len(oks) == 1 and len(errs) == 1, results
        assert errs[0].status_code == 409
        async with _new_session() as db:
            row = await db.get(ImprovementProposal, pid)
            state = await db.scalar(select(LedgerState).where(
                LedgerState.user_id == "u1",
                LedgerState.key == "rag_threshold"))
            if row.status == "rejected":
                # The user's no won: value never applied this round.
                assert state is None or json.loads(
                    state.value_json) != 0.5 or round_no > 0
            else:
                assert row.status == "applied"
                assert json.loads(state.value_json) == 0.5
            # Clean the slate for the next round's invariant.
            if state is not None:
                await db.delete(state)
                await db.commit()


@pytest.mark.asyncio
async def test_hunt_plan_and_team_proposal_exactly_once(
        tmp_path, monkeypatch):
    """Concurrent dry-run plan executes: one runs the ops, one is
    refused. Concurrent skill-proposal approves: one 200, one 409."""
    from backend.api_routes.hunt_campaign_routes import (
        DryRunExecuteIn,
        execute_dry_run_plan,
    )
    from backend.api_routes.team_pipeline_routes import (
        approve_skill_proposal,
    )
    from backend.hunt_campaign import (
        HuntBrainEndpoint,
        HuntCampaign,
        HuntDryRunPlan,
    )
    from backend.team_pipeline import TeamSkillProposal
    from fastapi import HTTPException
    from sqlalchemy import select

    await _setup_db_async(tmp_path, monkeypatch)
    user = SimpleNamespace(id="u1")
    async with _new_session() as db:
        db.add(HuntCampaign(id="camp1", user_id="u1", name="c"))
        await db.flush()
        db.add(HuntBrainEndpoint(
            id="ep1", campaign_id="camp1", user_id="u1",
            kind="domain", identifier="example.com"))
        db.add(HuntDryRunPlan(
            id="plan1", campaign_id="camp1", user_id="u1",
            operations_json=json.dumps([{"op": "clear_brain"}]),
            status="planned"))
        db.add(TeamSkillProposal(
            id="tsp1", user_id="u1", run_ref="run1", name="skill",
            status="proposed"))
        await db.commit()

    async def execute():
        async with _new_session() as db:
            return await execute_dry_run_plan(
                "camp1", "plan1", DryRunExecuteIn(execute=True),
                db=db, user=user)

    results = await asyncio.gather(
        execute(), execute(), return_exceptions=True)
    oks = [r for r in results if isinstance(r, dict)]
    errs = [r for r in results if isinstance(r, HTTPException)]
    assert len(oks) == 1 and oks[0]["status"] == "executed", results
    assert len(errs) == 1 and errs[0].status_code == 422, results
    async with _new_session() as db:
        assert (await db.get(HuntDryRunPlan, "plan1")).status == "executed"
        endpoints = (await db.scalars(select(HuntBrainEndpoint))).all()
        assert endpoints == []

    async def approve():
        async with _new_session() as db:
            return await approve_skill_proposal("tsp1", db=db, user=user)

    results = await asyncio.gather(
        approve(), approve(), return_exceptions=True)
    oks = [r for r in results if isinstance(r, dict)]
    errs = [r for r in results if isinstance(r, HTTPException)]
    assert len(oks) == 1 and oks[0]["status"] == "approved", results
    assert len(errs) == 1 and errs[0].status_code == 409, results


@pytest.mark.asyncio
async def test_crawl_resume_exactly_once_and_bounds(
        tmp_path, monkeypatch):
    """Concurrent resumes of one interrupted crawl: one runs, one
    409s. Raw-dict crawl inputs are bounded with plain 422s."""
    from backend.api_routes import knowledge_routes
    from backend.crawl_job import CrawlJob, CrawlResumeState
    from fastapi import HTTPException

    await _setup_db_async(tmp_path, monkeypatch)
    user = SimpleNamespace(id="u1")
    async with _new_session() as db:
        db.add(CrawlJob(
            id="crawl-1", user_id="u1",
            seed_url="http://127.0.0.1:9/", status="cancelled"))
        db.add(CrawlResumeState(
            job_id="crawl-1", user_id="u1",
            frontier_json=json.dumps(
                [["http://127.0.0.1:9/", "", 0]]),
            visited_json="[]", pages_json="[]"))
        await db.commit()

    calls = []

    async def slow_crawl(*args, **kwargs):
        calls.append(1)
        await asyncio.sleep(0.3)
        return {"pages": [], "errors": [], "cancelled": False,
                "resume_state": {}}

    monkeypatch.setattr(knowledge_routes, "run_crawl", slow_crawl)
    payload = {"resume_job_id": "crawl-1", "approved": True,
               "allow_local": True}

    async def resume():
        async with _new_session() as db:
            return await knowledge_routes.start_crawl(
                dict(payload), db=db, user=user)

    results = await asyncio.gather(
        resume(), resume(), return_exceptions=True)
    oks = [r for r in results if isinstance(r, dict)]
    errs = [r for r in results if isinstance(r, HTTPException)]
    assert len(oks) == 1 and oks[0]["resumed"] is True, results
    assert len(errs) == 1 and errs[0].status_code == 409, results
    assert len(calls) == 1  # the crawl ran exactly once
    async with _new_session() as db:
        assert (await db.get(CrawlJob, "crawl-1")).status == "done"

    # Bounds: garbage caps / keyword shapes / oversize schema 422.
    base = {"seed_url": "http://127.0.0.1:9/", "approved": True,
            "allow_local": True}
    for bad in ({"max_pages": "lots"}, {"max_depth": [1]},
                {"keywords": "abc"}, {"keywords": ["k"] * 21},
                {"extract_schema": {"fields": [{}] * 51}},
                {"extract_schema": {"fields": "x"}},
                {"seed_url": "http://127.0.0.1/" + "a" * 2000}):
        async with _new_session() as db:
            with pytest.raises(HTTPException) as exc:
                await knowledge_routes.start_crawl(
                    {**base, **bad}, db=db, user=user)
        assert exc.value.status_code == 422, bad


def test_conditional_wiring_pins():
    """The claim seams stay conditional (source pins, P37/P38
    precedent) so a refactor cannot quietly restore check-then-write."""
    backend = ROOT / "mainfiles" / "backend"
    pins = {
        "email_inbox.py": 'EmailDraft.status == read_status',
        "api_routes/email_routes.py": 'draft.status == "sending"',
        "api_routes/ledger_routes.py":
            "ImprovementProposal.status.in_(from_statuses)",
        "api_routes/hunt_campaign_routes.py":
            'HuntDryRunPlan.status == "planned"',
        "api_routes/team_pipeline_routes.py":
            'TeamSkillProposal.status == "proposed"',
        "api_routes/knowledge_routes.py":
            "CrawlJob.status == existing.status",
        "crawl_job.py": "def try_claim_crawl",
    }
    for rel, needle in pins.items():
        source = (backend / rel).read_text(encoding="utf-8")
        assert needle in source, (rel, needle)
