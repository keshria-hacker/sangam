"""FIX36-D hunt — speed/performance/memory/security.

6 defect groups fixed:

1. PAT fetch/heavy doors still open: HF repo inspect (fetch with
   the stored HF token), backup verify (copy + hash a whole
   backup folder), skill-registry reload (rescan every skill
   definition from disk), code-map refresh (walk/rebuild the
   workspace graph), plus shape guards — a read PAT could force
   the /models catalogue probe via x-sangam-refresh and load a
   local model via ?warm=. Session-only / ignored for a PAT now.
2. Agent list shipped every system_prompt (100 agents: 1.05 MB)
   for hub cards that load the chosen agent from detail.
   system_prompt omitted from the list.
3. Automation run history hauled/parsed state_before/after whole
   plus full diff/detail (50 legacy rows: 1.26 MB) for a screen
   showing status/detail/diff[:600]. SQL-capped at the write
   bounds; ordinary rows identical.
4. Workflow run history shipped input + output + node_results
   on top of steps — the same step data three times (100 runs:
   3.07 MB). Light list rows omit the duplicates; detail whole.
5. git_head_ref read packed-refs whole + splitlines (12.7 MB /
   200k refs: 35 MB peak) and pointer/HEAD/ref files uncapped.
   Streamed/capped; same answer.
6. Secret scrub leaked AI-provider *_key prefixes, disk-
   encryption keys, puk/wifi/hotspot codes and tacacs_key, in
   both mirrored pattern lists.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _db():
    import importlib
    import pkgutil

    import backend
    import backend.account_security_models  # noqa: F401
    import backend.lan_pairing  # noqa: F401
    import backend.models  # noqa: F401
    import backend.note_graph_models  # noqa: F401

    for mod in pkgutil.iter_modules(backend.__path__):
        if mod.name.endswith("_models"):
            importlib.import_module(f"backend.{mod.name}")
    from backend.database import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    return async_sessionmaker(engine, class_=AsyncSession,
                              expire_on_commit=False)


def _user(db):
    from backend.models import User

    db.add(User(id="u1", username="u1", password_salt="s",
                password_hash="x"))
    return SimpleNamespace(id="u1")


# ---------------------------------------------------------------- G1 PAT

def test_pat_fetch_heavy_doors_session_only():
    from backend.account_security import pat_allows

    blocked = [
        "/api/models/hf/inspect",
        "/api/backups/b1/verify",
        "/api/agents/registry-freshness/refresh",
        "/api/knowledge/code-map/refresh",
    ]
    for path in blocked:
        for scopes in (["admin-lite"], ["chat"], ["read"], ["notify"]):
            assert not pat_allows(scopes, "POST", path), (scopes, path)
    # Backup reads are session-only. Ordinary reads and chat writes remain available.
    assert pat_allows(["read"], "GET", "/api/models")
    assert not pat_allows(["read"], "GET", "/api/backups")
    assert pat_allows(["read"], "GET", "/api/agents/registry-freshness")
    assert pat_allows(["admin-lite"], "POST", "/api/chats/c1/messages")


def test_models_force_refresh_and_warm_ignored_for_pat(monkeypatch):
    from backend.api_routes import models_routes

    seen = {}

    async def fake_catalog(db, user_id, force=False):
        seen["force"] = force
        # FIX45-D: get_models serves the cached entry's wire body.
        return None, None, [], set(), False

    monkeypatch.setattr(
        models_routes, "_cached_catalog_entry", fake_catalog)
    pat = SimpleNamespace(headers={
        "authorization": "Bearer sg_pat_test123",
        "x-sangam-refresh": "1"})
    session = SimpleNamespace(headers={"x-sangam-refresh": "1"})

    async def run():
        await models_routes.get_models(
            SimpleNamespace(), db=None, user=SimpleNamespace(id="u1"),
            request=pat)
        assert seen["force"] is False
        await models_routes.get_models(
            SimpleNamespace(), db=None, user=SimpleNamespace(id="u1"),
            request=session)
        assert seen["force"] is True

    asyncio.run(run())

    warmed = []
    monkeypatch.setattr(models_routes, "schedule_ollama_preload",
                        warmed.append)

    async def fake_fetch():
        return [SimpleNamespace(
            id="ollama::qwen", name="qwen", provider="ollama",
            provider_label=None, litellm_id="ollama/qwen",
            context_window=None, input_price_per_token_usd=None,
            output_price_per_token_usd=None, capabilities=None)]

    fetched = []

    async def counting_fetch(**kwargs):
        fetched.append(1)
        return await fake_fetch()

    monkeypatch.setattr(
        models_routes, "fetch_ollama_models", counting_fetch)

    # P51B101-G: P51B7-E — a PAT reads the cached catalogue
    # and never probes the local engine, so seed the cache
    # instead of expecting the live fetch to serve it.
    async def fake_cached(db, user_id, force=False):
        return [SimpleNamespace(
            id="ollama::qwen", name="qwen", provider="ollama",
            litellm_id="ollama/qwen")], set(), False

    monkeypatch.setattr(
        models_routes, "_cached_catalog", fake_cached)

    async def run_warm():
        out = await models_routes.get_provider_models(
            "ollama", warm="qwen", request=pat, db=None,
            user=SimpleNamespace(id="u1"))
        assert out and warmed == [] and fetched == []
        await models_routes.get_provider_models(
            "ollama", warm="qwen", request=session, db=None,
            user=SimpleNamespace(id="u1"))
        assert warmed == ["qwen"]

    asyncio.run(run_warm())


# ------------------------------------------------------------- G2-G4 lists

def test_agent_automation_workflow_light_lists():
    from backend.api_routes.agents_routes import get_agent, list_agents
    from backend.api_routes.automations_routes import list_automation_runs
    from backend.api_routes.workflows_routes import get_run, list_runs
    from backend.models import (
        Automation,
        AutomationRun,
        CustomAgent,
        Workflow,
        WorkflowRun,
    )

    maker = _db()

    async def run():
        async with maker() as db:
            user = _user(db)
            db.add(CustomAgent(
                id="ag1", user_id="u1", name="A", description="d",
                system_prompt="s" * 5000, tool_names='["web"]',
                skill_names="[]", tags="[]", suggested_prompts="[]"))
            db.add(Automation(
                id="a1", user_id="u1", name="A", trigger="daily",
                action="agent", enabled=True, config_json="{}"))
            db.add(AutomationRun(
                id="ar1", automation_id="a1", user_id="u1", status="ok",
                changed=True, model_invoked=False,
                state_before_json=json.dumps({
                    "hash": "h1", "excerpt": "price 10\n",
                    "condition": False,
                    "checked_at": "2026-12-19T00:00:00+00:00",
                    "legacy_blob": "b" * 5000}),
                state_after_json=json.dumps({
                    "hash": "h2", "excerpt": "price 12\n",
                    "condition": True,
                    "checked_at": "2026-12-19T01:00:00+00:00"}),
                diff_text="d" * 5000, detail="e" * 5000))
            db.add(AutomationRun(
                id="ar2", automation_id="a1", user_id="u1", status="ok",
                state_before_json="{broken", state_after_json="[1]",
                diff_text="", detail=""))
            db.add(Workflow(
                id="wf1", user_id="u1", name="W",
                definition_json=json.dumps(
                    {"nodes": [{"id": "n1", "type": "text"}],
                     "edges": []}),
                trigger="manual", enabled=True))
            db.add(WorkflowRun(
                id="wr1", workflow_id="wf1", user_id="u1",
                status="succeeded",
                input_json=json.dumps({"x": "i" * 5000}),
                output_json=json.dumps({"x": "o" * 5000}),
                node_results_json=json.dumps({"n1": {
                    "status": "succeeded",
                    "input": {"x": "i" * 100},
                    "output": {"x": "o" * 100}}})))
            await db.commit()
        async with maker() as db:
            agents = await list_agents(db=db, current_user=user)
            assert agents[0]["name"] == "A"
            assert "system_prompt" not in agents[0]
            assert "s" * 100 not in json.dumps(agents)
            detail = await get_agent("ag1", db=db, current_user=user)
            assert detail["system_prompt"] == "s" * 5000

            runs = (await list_automation_runs(
                "a1", request=empty_request(), db=db, user=user))["runs"]
            by_id = {r["id"]: r for r in runs}
            assert by_id["ar1"]["state_before"] == {
                "hash": "h1", "excerpt": "price 10\n",
                "condition": False,
                "checked_at": "2026-12-19T00:00:00+00:00"}
            assert by_id["ar1"]["state_after"]["condition"] is True
            assert by_id["ar1"]["diff"] == "d" * 2000
            assert by_id["ar1"]["detail"] == "e" * 1000
            assert "b" * 100 not in json.dumps(runs)
            # Corrupt / non-object state degrades as before.
            assert by_id["ar2"]["state_before"] == {}
            assert by_id["ar2"]["state_after"] == {}

            wruns = (await list_runs("wf1", db=db, user=user))["runs"]
            assert wruns[0]["steps"][0]["status"] == "succeeded"
            assert wruns[0]["summary"]["completed"] == 1
            for heavy in ("input", "output", "node_results"):
                assert heavy not in wruns[0]
            assert "i" * 1000 not in json.dumps(wruns)
            detail = await get_run("wf1", "wr1", db=db, user=user)
            assert detail["input"] == {"x": "i" * 5000}
            assert detail["node_results"]["n1"]["status"] == "succeeded"

    asyncio.run(run())


# ---------------------------------------------------------- G5 packed-refs

def test_git_head_ref_streams_packed_refs(tmp_path):
    from backend.kb_sync import git_head_ref

    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    lines = [f"{'a' * 40} refs/heads/other{i}\n" for i in range(50000)]
    lines.append(f"{'b' * 40} refs/heads/main\n")
    (git / "packed-refs").write_text("".join(lines), encoding="utf-8")

    tracemalloc.start()
    try:
        assert git_head_ref(tmp_path) == "main@bbbbbbbbbbbb"
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    # Was ~2.7x the file (read + splitlines copies).
    assert peak < 1024 * 1024, peak

    # Loose ref and detached HEAD still answer as before.
    (git / "refs" / "heads" / "main").write_text("c" * 40 + "\n", encoding="utf-8")
    assert git_head_ref(tmp_path) == "main@cccccccccccc"
    (git / "HEAD").write_text("d" * 40 + "\n", encoding="utf-8")
    assert git_head_ref(tmp_path) == "d" * 12


# ---------------------------------------------------------------- G6 scrub

@pytest.mark.parametrize("value", [
    "gemini_key=abc12345",
    "groq_key=abc12345",
    "mistral_key=abc12345",
    "cohere_key=abc12345",
    "deepseek_key=abc12345",
    "perplexity_key=abc12345",
    "xai_key=abc12345",
    "openrouter_key=abc12345",
    "huggingface_key=abc12345",
    "replicate_key=abc12345",
    "elevenlabs_key=abc12345",
    "bitlocker_key=123456-123456",
    "filevault_key=ABCD1234",
    "luks_key=abc12345",
    "volume_key=abc12345",
    "tacacs_key=abc12345",
    "hotspot_key=abc12345",
    "puk_code=12345678",
    "wifi_code=abc12345",
    "hotspot_code=abc12345",
])
def test_scrub_new_shapes_both_lists(value):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    secret = value.split("=", 1)[1]
    assert secret not in redact_secrets(value), value
    assert secret not in redact_error_message(value), value


@pytest.mark.parametrize("value", [
    "sort_key=abc12345",
    "cache_key=abc12345",
    "primary_key=abc12345",
    "public_key=abc12345",
    "status_code=200",
    "token_count=12345",
    "promo_code=ABC12345",
    "volume is required",
    "wifi code is required",
])
def test_scrub_ordinary_bookkeeping_survives(value):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    assert redact_secrets(value) == value
    assert redact_error_message(value) == value
