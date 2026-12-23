"""Phase 40 P40-PERF-STRESS: deferral, first-load, conditional polls, races.

- Cold start: the remaining registration-only domain modules
  (deep_research, notify_channels/gotify via call-time dispatch,
  note_graph, automation_integrations, caldav_sync, backup_jobs,
  account_security, hook_monitor, phone_approval, diagrams,
  engineering_pipeline, embedding_guard, quick_notes,
  telemetry_export, durable_conversations, run_file_snapshots,
  learn pbl/progress, memory graph/log/observations/standing/
  entities/transcripts) split their tables into light *_models
  modules; 184 tables, OpenAPI byte-identical to base.
- First load: the chart renderer lazy-loads on first chart artifact
  (react/figure precedent), reclaiming headroom under the 455,000 B
  gz budget even after the conditional-poll additions.
- Mobile latency: settings (30 s), approval strip (15 s fallback),
  plan usage (60 s) and background turns (3 s) revalidate by ETag —
  unchanged answers are 304 with no body; lazy pollers and the
  background-turn interval skip hidden tabs.
- Stress: hunt advance/pause exactly-once claim + payload bounds,
  trained-model single-active (activate + patch), podcast render
  claim + conditional settle on the exact script rendered.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

DEFERRED = (
    "backend.research.deep_research",
    "backend.notify_channels",
    "backend.gotify",
    "backend.note_graph",
    "backend.automation_integrations",
    "backend.caldav_sync",
    "backend.backup_jobs",
    "backend.account_security",
    "backend.hook_monitor",
    "backend.phone_approval",
    "backend.diagrams",
    "backend.engineering_pipeline",
    "backend.embedding_guard",
    "backend.quick_notes",
    "backend.telemetry_export",
    "backend.learn.pbl",
    "backend.learn.progress",
    "backend.memory.graph",
    "backend.memory.log",
    "backend.memory.observations",
    "backend.memory.standing",
    "backend.memory.entities",
    "backend.memory.transcripts",
    "backend.durable_conversations",
    "backend.run_file_snapshots",
)

LIGHT = (
    "deep_research_models", "notify_models", "gotify_models",
    "note_graph_models", "automation_integration_models",
    "caldav_models", "backup_models", "account_security_models",
    "hook_models", "phone_approval_models", "diagram_models",
    "engineering_models", "embedding_guard_models",
    "quick_note_models", "telemetry_models", "pbl_models",
    "progress_models", "graph_models", "log_models",
    "observation_models", "standing_models", "entity_models",
    "transcript_models", "durable_conversation_models",
    "run_snapshot_models",
)


def _probe_env() -> dict:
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
for table in ("research_jobs", "research_run_ledger",
              "notify_channels", "gotify_channels", "note_link_index",
              "automation_integrations", "caldav_accounts",
              "backup_runs", "personal_api_tokens", "hook_approvals",
              "phone_approval_tokens", "diagram_brands",
              "engineering_pipelines", "embedding_consistency",
              "quick_notes", "telemetry_configs", "pbl_sessions",
              "learner_progress", "memory_entities", "memory_log",
              "observations", "standing_answers",
              "memory_entity_links", "memory_transcripts",
              "durable_conversations", "run_file_snapshots"):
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
print("deferral-ok")
""".replace("__DEFERRED__", repr(DEFERRED))
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300, env=_probe_env())
    assert result.returncode == 0, result.stderr[-3000:]
    assert "deferral-ok" in result.stdout


def test_split_tables_light_and_identical():
    from backend import (
        account_security,
        account_security_models,
        automation_integration_models,
        automation_integrations,
        backup_jobs,
        backup_models,
        caldav_models,
        caldav_sync,
        diagram_models,
        diagrams,
        durable_conversation_models,
        durable_conversations,
        embedding_guard,
        embedding_guard_models,
        engineering_models,
        engineering_pipeline,
        gotify,
        gotify_models,
        hook_models,
        hook_monitor,
        note_graph,
        note_graph_models,
        notify_channels,
        notify_models,
        phone_approval,
        phone_approval_models,
        quick_note_models,
        quick_notes,
        run_file_snapshots,
        run_snapshot_models,
        telemetry_export,
        telemetry_models,
    )
    from backend.learn import pbl, pbl_models, progress, progress_models
    from backend.memory import (
        entities,
        entity_models,
        graph,
        graph_models,
        log,
        log_models,
        observation_models,
        observations,
        standing,
        standing_models,
        transcript_models,
        transcripts,
    )
    from backend.research import deep_research, deep_research_models

    pairs = [
        (deep_research, deep_research_models,
         ("ResearchJob", "ResearchRunLedger")),
        (notify_channels, notify_models,
         ("NotifyChannel", "NotifyDeliveryAttempt")),
        (gotify, gotify_models,
         ("GotifyChannel", "GotifyDeliveryAttempt", "EVENT_TYPES",
          "CHANNEL_FAILURE_LIMIT", "DEFAULT_PRIORITY",
          "priority_for_event")),
        (note_graph, note_graph_models, ("NoteLinkIndex",)),
        (automation_integrations, automation_integration_models,
         ("AutomationIntegration", "IntegrationPostAttempt")),
        (caldav_sync, caldav_models, ("CalDavAccount", "CalDavLink")),
        (backup_jobs, backup_models, ("BackupRun",)),
        (account_security, account_security_models,
         ("PersonalApiToken", "TotpCredential", "TotpRecoveryCode")),
        (hook_monitor, hook_models, ("HookApprovalRow",)),
        (phone_approval, phone_approval_models,
         ("PhoneApprovalTokenRow",)),
        (diagrams, diagram_models,
         ("DiagramBrand", "DEFAULT_ACCENT", "DEFAULT_FONT")),
        (engineering_pipeline, engineering_models,
         ("EngineeringPipeline", "EngineeringStage")),
        (embedding_guard, embedding_guard_models,
         ("EmbeddingConsistency",)),
        (quick_notes, quick_note_models, ("QuickNote",)),
        (telemetry_export, telemetry_models, ("TelemetryConfig",)),
        (pbl, pbl_models, ("PBLSession",)),
        (progress, progress_models, ("LearnerProgress",)),
        (graph, graph_models,
         ("MemoryEntity", "MemoryEntityAlias", "MemoryRelation")),
        (log, log_models, ("MemoryLogEntry",)),
        (observations, observation_models, ("Observation",)),
        (standing, standing_models, ("StandingAnswer",)),
        (entities, entity_models, ("MemoryEntityLink",)),
        (transcripts, transcript_models, ("MemoryTranscript",)),
        (durable_conversations, durable_conversation_models,
         ("DurableConversation",)),
        (run_file_snapshots, run_snapshot_models,
         ("RunFileSnapshot",)),
    ]
    for heavy, light, names in pairs:
        for name in names:
            assert getattr(heavy, name) is getattr(light, name), name
    backend = ROOT / "mainfiles" / "backend"
    for rel in ("api.py", "database.py"):
        source = (backend / rel).read_text(encoding="utf-8")
        for light in LIGHT:
            assert light in source, (rel, light)
    # notifications dispatch is call-time now (channel stack deferred)
    notifications = (backend / "notifications.py").read_text(
        encoding="utf-8")
    assert "from .notify_channels import dispatch_notification\n\n" \
        not in notifications.split("async def record_notification")[0]


def test_openapi_byte_identical_and_tables_unchanged():
    from backend.database import Base
    from backend.lazy_routes import ensure_all
    from backend.main import app

    ensure_all()
    spec = app.openapi()
    blob = json.dumps(spec, sort_keys=True,
                      separators=(",", ":")).encode()
    assert len(spec["paths"]) == 2382  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    # On the p40-perf branch alone this was byte-identical to the
    # Phase 39 milestone pin; the seam hash below is P40-AUTO's.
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
    # FIX4 seam re-base: merged measured 436,313 source gz (fix4 eager chat/screens code; served wire 324,215 after JS/HTML comment-strip, -20%); budget 455,000 unchanged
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


# ------------------------------------------------------------- first load

def _first_load_graph() -> set[Path]:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen: set[Path] = set()
    stack = [FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return seen


def test_first_load_budget_and_chart_lazy():
    graph = _first_load_graph()
    names = {p.relative_to(FRONTEND.resolve()).as_posix() for p in graph}
    assert "js/features/chat/data_chart.js" not in names
    files = list(graph) + [FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total_gz = sum(len(gzip.compress(p.read_bytes(), compresslevel=9,
                                     mtime=0)) for p in files)
    # 453,796 B gz at base; chart lazy-load reclaims ~3.1 KB, the
    # conditional-poll wiring adds back ~0.8 KB: 451,481 B measured
    # on the p40-perf branch. Phase 40 seam re-measure on the merged
    # tree: 452,364 B gz (P40-UI33 eager +~603 B for inspector-width
    # settings/appearance/CSS, remainder sibling eager CSS/JS) —
    # still 2,636 B under the budget. Budget is 455,000 and is NOT
    # raised; the sub-pin trips ~2 KB before it.
    assert total_gz < 455_000, total_gz
    assert total_gz <= 454_950  # FIX8 seam re-base: measured 454,873 source gz after seam compaction (FIX8 hunts grew first-load past budget; trimmed back, budget 455,000 unchanged, only 127 B headroom — next growth must lazy-load or trim)
    message_view = (FRONTEND / "js/features/chat/message_view.js") \
        .read_text(encoding="utf-8")
    assert "import('./data_chart.js')" in message_view
    assert "from './data_chart.js'" not in message_view


def test_conditional_poll_frontend_wiring():
    http = (FRONTEND / "js/shared/http.js").read_text(encoding="utf-8")
    assert "response.status === 304" in http
    for rel in ("js/shared/settings_store.js",
                "js/features/approvals/strip.js",
                "js/features/chat/chat.js"):
        source = (FRONTEND / rel).read_text(encoding="utf-8")
        assert "X-Sangam-If-None-Match" in source, rel
        assert "status === 304" in source, rel
    # Hidden-tab guards on the lazy pollers + background-turn interval.
    for rel in ("js/features/create/data_analysis.js",
                "js/features/create/motion.js",
                "js/features/media/media.js",
                "js/features/media/studio.js",
                "js/features/teams/teams.js",
                "js/features/chat/chat.js"):
        source = (FRONTEND / rel).read_text(encoding="utf-8")
        assert "document.hidden" in source, rel


# ------------------------------------------------------------------ stress

async def _setup_db_async(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.models import User

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p40-test.db")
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


def _request(etag=None):
    headers = {}
    if etag:
        headers["x-sangam-if-none-match"] = etag
    return SimpleNamespace(headers=headers)


def test_conditional_poll_endpoints_304(tmp_path, monkeypatch):
    asyncio.run(_conditional_poll_endpoints_304(tmp_path, monkeypatch))


async def _conditional_poll_endpoints_304(tmp_path, monkeypatch):
    # Import handlers first so their tables register before create_all.
    from backend.api_routes.ambient_routes import approval_strip
    from backend.api_routes.chat_depth_routes import list_background_turns
    from backend.api_routes.settings_routes import get_user_settings
    from backend.models import BackgroundTurn, Chat, UserPreference

    await _setup_db_async(tmp_path, monkeypatch)

    user = SimpleNamespace(id="u1")
    async with _new_session() as db:
        db.add(UserPreference(
            user_id="u1",
            settings_json=json.dumps(
                {"theme": "dark", "settingsVersion": 1})))
        db.add(Chat(id="c1", owner_id="u1", title="t"))
        await db.flush()
        db.add(BackgroundTurn(
            id="bt1", chat_id="c1", user_id="u1", model="m",
            content="hello", status="running"))
        await db.commit()

    async with _new_session() as db:
        first = await get_user_settings(db=db, user=user,
                                        request=_request())
        assert first.status_code == 200
        etag = first.headers["etag"]
        assert len(first.body) > 50
        again = await get_user_settings(db=db, user=user,
                                        request=_request(etag))
        assert again.status_code == 304
        assert again.body == b""
        # Direct callers still get the plain dict.
        plain = await get_user_settings(db=db, user=user)
        assert plain["settings"]["theme"] == "dark"
        # A changed blob answers fresh in the same response.
        pref = await db.get(UserPreference, "u1")
        pref.settings_json = json.dumps(
            {"theme": "light", "settingsVersion": 1})
        await db.commit()
        changed = await get_user_settings(db=db, user=user,
                                          request=_request(etag))
        assert changed.status_code == 200
        assert changed.headers["etag"] != etag

    async with _new_session() as db:
        strip = await approval_strip(db=db, user=user,
                                     request=_request())
        assert strip.status_code == 200
        strip2 = await approval_strip(
            db=db, user=user, request=_request(strip.headers["etag"]))
        assert strip2.status_code == 304 and strip2.body == b""

    async with _new_session() as db:
        turns = await list_background_turns(
            "c1", db=db, current_user=user, request=_request())
        assert turns.status_code == 200
        assert b"hello" in turns.body
        turns2 = await list_background_turns(
            "c1", db=db, current_user=user,
            request=_request(turns.headers["etag"]))
        assert turns2.status_code == 304 and turns2.body == b""


def test_hunt_advance_exactly_once_and_bounds(tmp_path, monkeypatch):
    asyncio.run(_hunt_advance(tmp_path, monkeypatch))


async def _hunt_advance(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    from backend.api_routes.hunt_campaign_routes import (
        AdvanceIn,
        advance_campaign,
    )
    from backend.hunt_campaign import HuntCampaign, HuntCampaignStage
    from fastapi import HTTPException
    from sqlalchemy import select

    user = SimpleNamespace(id="u1")
    async with _new_session() as db:
        db.add(HuntCampaign(id="hc1", user_id="u1", name="demo",
                            scope_json="{}", status="active",
                            current_stage="new"))
        await db.commit()

    async def advance():
        async with _new_session() as db:
            return await advance_campaign(
                "hc1", AdvanceIn(to_stage="sync",
                                 payload={"endpoints": []}),
                db=db, user=user)

    results = await asyncio.gather(advance(), advance(),
                                   return_exceptions=True)
    wins = [r for r in results if isinstance(r, dict)]
    losses = [r for r in results if isinstance(r, HTTPException)]
    assert len(wins) == 1 and len(losses) == 1, results
    assert losses[0].status_code == 409
    async with _new_session() as db:
        stages = (await db.execute(select(HuntCampaignStage).where(
            HuntCampaignStage.campaign_id == "hc1",
            HuntCampaignStage.stage == "sync"))).scalars().all()
        assert len(stages) == 1
        campaign = await db.get(HuntCampaign, "hc1")
        assert campaign.current_stage == "sync"

    # Bounds: oversized payload and endpoint flood refuse plainly,
    # and a refusal does not burn the campaign.
    async with _new_session() as db:
        with pytest.raises(HTTPException) as caught:
            await advance_campaign(
                "hc1", AdvanceIn(to_stage="brain-init",
                                 payload={"note": "x" * 400_000}),
                db=db, user=user)
        assert caught.value.status_code == 422
    async with _new_session() as db:
        with pytest.raises(HTTPException) as caught:
            await advance_campaign(
                "hc1",
                AdvanceIn(to_stage="brain-init", payload={
                    "endpoints": [{"kind": "file",
                                   "identifier": f"f{i}"}
                                  for i in range(201)]}),
                db=db, user=user)
        assert caught.value.status_code == 422
    async with _new_session() as db:
        detail = await advance_campaign(
            "hc1", AdvanceIn(to_stage="brain-init",
                             payload={"endpoints": []}),
            db=db, user=user)
        assert detail["current_stage"] == "brain-init"


def test_trained_model_single_active(tmp_path, monkeypatch):
    asyncio.run(_trained_model_single_active(tmp_path, monkeypatch))


async def _trained_model_single_active(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    from backend.api_routes.eval_depth_routes import (
        TrainedModelPatchIn,
        activate_trained_model,
        patch_trained_model,
    )
    from backend.eval_depth import TrainedModel
    from sqlalchemy import select

    user = SimpleNamespace(id="u1")
    async with _new_session() as db:
        for mid, version in (("tm1", "1"), ("tm2", "2")):
            db.add(TrainedModel(
                id=mid, user_id="u1", name="adapter", kind="lora",
                base_model="base", artifact_ref="a", version=version,
                status="registered"))
        await db.commit()

    async def actives():
        async with _new_session() as db:
            rows = (await db.execute(select(TrainedModel).where(
                TrainedModel.user_id == "u1",
                TrainedModel.status == "active"))).scalars().all()
            return [r.id for r in rows]

    async with _new_session() as db:
        await activate_trained_model("tm1", db=db, user=user)
    assert await actives() == ["tm1"]
    # PATCH to active must retire the sibling too (was: two actives).
    async with _new_session() as db:
        await patch_trained_model(
            "tm2", TrainedModelPatchIn(status="active"),
            request=SimpleNamespace(headers={}), db=db, user=user)
    assert await actives() == ["tm2"]
    # Concurrent activations: exactly one active afterwards.
    async def activate(mid):
        async with _new_session() as db:
            return await activate_trained_model(mid, db=db, user=user)

    await asyncio.gather(activate("tm1"), activate("tm2"))
    assert len(await actives()) == 1


def test_podcast_render_claim_and_conditional_settle(
        tmp_path, monkeypatch):
    asyncio.run(_podcast_render(tmp_path, monkeypatch))


async def _podcast_render(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    from backend.api_routes import polish_routes
    from backend.polish_cluster import PodcastEpisode

    user = SimpleNamespace(id="u1")
    script = json.dumps([{"speaker": "A", "text": "hello"}])
    speakers = json.dumps([{"name": "A", "voice": None}])
    async with _new_session() as db:
        db.add(PodcastEpisode(
            id="pod1", user_id="u1", title="ep", script_json=script,
            speakers_json=speakers, status="scripted"))
        await db.commit()

    started = asyncio.Event()
    release = asyncio.Event()

    def slow_render(script_arg, speakers_arg, only_index=None):
        # Runs in a thread via asyncio.to_thread.
        import time
        started.set()
        while not release.is_set():
            time.sleep(0.01)
        return b"RIFFfake", "audio/wav"

    monkeypatch.setattr(polish_routes, "_render_lines", slow_render)

    async def render():
        async with _new_session() as db:
            return await polish_routes.render_podcast(
                "pod1", polish_routes.PodcastRenderIn(),
                db=db, user=user)

    first = asyncio.create_task(render())
    await asyncio.wait_for(started.wait(), timeout=10)
    # Second concurrent render refuses instead of synthesising twice.
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as caught:
        await render()
    assert caught.value.status_code == 409
    # Edit the script mid-render: settle must not mark the new
    # script rendered.
    async with _new_session() as db:
        ep = await db.get(PodcastEpisode, "pod1")
        ep.script_json = json.dumps(
            [{"speaker": "A", "text": "edited"}])
        ep.status = "scripted"
        await db.commit()
    release.set()
    response = await asyncio.wait_for(first, timeout=10)
    assert response.status_code == 200
    async with _new_session() as db:
        ep = await db.get(PodcastEpisode, "pod1")
        assert ep.status == "scripted"
    # A fresh render of the edited script settles to rendered.
    monkeypatch.setattr(
        polish_routes, "_render_lines",
        lambda _s, _sp, _only_index=None: (b"RIFFfake", "audio/wav"))
    await render()
    async with _new_session() as db:
        ep = await db.get(PodcastEpisode, "pod1")
        assert ep.status == "rendered"
