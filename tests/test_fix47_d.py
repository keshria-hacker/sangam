"""FIX47-D hunt — speed/performance/memory.

Groups fixed (bench before -> after, throttled VM; catalogue
rounds counted with a 50 ms fake probe, payloads exact):

1. First load 453,823 B gz -> 453,680 (budget 455,000 unchanged):
   43 dead CSS rules + 1 pruned selector (legacy agent/ca step
   twins of the rl- runlog, insp-prov, team-specialist/meta/
   output, provider-health variants, sg-preset-swatches,
   sg-quick-mix, sg-skel-cards, reasoning-unsupported, tool-off,
   run-error, shortcuts-body, flex-row-gap, gateway status
   colours) with zero token references in JS/HTML/Python/tests
   and no dynamic construction. Dynamic families kept. The
   sidebar identical-render fingerprint (group 6) rides inside
   the saving.
2. Team/crew monitor 5 s poll probed every linked provider +
   Ollama twice per tick to earn its 304 (default_model_id's own
   list_models round + context windows'): 6 polls = 12 catalogue
   rounds. One cached snapshot (default + windows, 30 s fresh —
   the GET /models window, bounded 8 users) serves both
   monitors: 6 polls = 1 round. Rows still read live each poll.
3. Goal-artifact list hauled/parsed/shipped checkpoints +
   evidence whole (50 artifacts: 1,092,155 B). Light columns +
   SQL counts (corrupt blob counts 0): 33,905 B. Detail/export/
   create still whole.
4. Gateway alias save resolved each target with its own
   catalogue probe (10 aliases = 10 rounds) and the gateway
   model list probed twice (catalogue + default). One shared
   resolution context per batch; default derived from the
   fetched catalogue. Refusal still names the alias.
5. Delegated-runs 5 s poll hauled every error whole to earn its
   304 (20 x 50 KB: 1,002,920 B body, ~3.9 MB peak). Light
   fingerprint first (scalars + length/head/tail of text
   columns); unchanged 304/0 B, changed identical body, plain
   callers keep the plain dict.
6. Sidebar rebuilt hundreds of chat rows (+ listeners) on every
   turn end/title update/list reload even when identical.
   Render fingerprint over every shown input skips the rebuild;
   focus and inline rename survive.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

from test_fix36_perf import _db, _user  # noqa: E402
from test_fix43_speed import _first_load  # noqa: E402


def _request(etag=None):
    headers = {}
    if etag:
        headers["x-sangam-if-none-match"] = etag
    return SimpleNamespace(headers=headers)


def test_first_load_dead_css_gone_sidebar_fingerprint():
    total, _names = _first_load()
    assert total <= 455_000, total  # budget unchanged, never raised
<<<<<<< HEAD
    assert total == 421_455, total  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert total == 420_096, total  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    assert total < 455_000  # headroom 651, budget unchanged
    css = (_FE / "css/style.css").read_text(encoding="utf-8")
    for dead in (".agent-step{", ".agent-thought", ".ca-step{",
                 ".ca-tool-name", ".insp-prov", ".team-specialist{",
                 ".team-meta{", ".provider-health-open",
                 ".sg-preset-swatches", ".sg-quick-mix",
                 ".sg-skel-cards", ".reasoning-unsupported",
                 ".tool-off", ".run-error", ".shortcuts-body",
                 ".flex-row-gap{", ".chat-messages",
                 ".rl-tool-name", "#gatewayStatusLine"):
        assert dead not in css, dead
    # Live twins and dynamic families stay. .team-card moved to
    # lazy surfaces.css in the P51B91-A first-load reclaim, so
    # live families are checked across first-load + lazy CSS.
    lazy = (_FE / "css/surfaces.css").read_text(encoding="utf-8")
    for live in (".rl-step", ".rl-result", ".agent-steps",
                 ".ca-log", ".doc-ok", ".sg-skel-card",
                 ".team-card", ".provider-health{"):
        assert live in css or live in lazy, live
    assert css.count("{") == css.count("}")
    sidebar = (_FE / "js/features/sidebar/sidebar.js").read_text(
        encoding="utf-8")
    assert "lastHistoryRender" in sidebar
    assert "getActiveChatId(), getPinnedIds()" in sidebar


def test_monitor_catalogue_snapshot_once_per_window(monkeypatch):
    Session = _db()
    from backend import llm
    from backend.team_mailbox import (
        monitor_rows_for_team,
        reset_monitor_catalog_cache,
    )

    reset_monitor_catalog_cache()
    calls = {"list": 0, "default_models": None}

    async def fake_list(db, user_id=None):
        calls["list"] += 1
        return [SimpleNamespace(id="mock::m", context_window=1000)]

    async def fake_default(db, user_id=None, models=None):
        calls["default_models"] = models
        return models[0].id if models else None

    monkeypatch.setattr(llm, "list_models", fake_list)
    monkeypatch.setattr(llm, "default_model_id", fake_default)

    async def run():
        async with Session() as db:
            _user(db)
            from backend.models import AgentRun

            db.add(AgentRun(
                id="run-researcher", user_id="u1", kind="team",
                title="Team research — researcher: task",
                model="mock::m", status="done", tokens=60,
                steps_json="x" * 5000))
            await db.commit()
            outs = [await monitor_rows_for_team(
                db, user_id="u1", team_id="research")
                for _ in range(6)]
            return outs

    outs = asyncio.run(run())
    # 6 polls, ONE catalogue round (was 12: default + windows).
    assert calls["list"] == 1, calls
    # Default derived from the fetched catalogue, not re-probed.
    assert calls["default_models"] is not None
    rows = {r["agent_id"]: r for r in outs[-1]["agents"]}
    assert rows["researcher"]["tokens"] == 60
    assert rows["researcher"]["context_pct"] == 6.0
    assert rows["researcher"]["context_window"] == 1000
    assert all(out == outs[0] for out in outs)
    reset_monitor_catalog_cache()


def test_goal_artifact_list_light_detail_whole(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "FEATURE_MULTI_AGENT", True)
    Session = _db()

    async def run():
        async with Session() as db:
            user = _user(db)
            from backend.api_routes.team_pipeline_routes import (
                get_goal_artifact,
                list_goal_artifacts,
            )
            from backend.team_pipeline import TeamGoalArtifact

            db.add(TeamGoalArtifact(
                id="g1", user_id="u1", goal="Ship it",
                checkpoints_json=json.dumps(
                    [{"label": "x" * 500, "status": "done"}] * 20),
                evidence_json=json.dumps(
                    [{"ref": "y" * 500, "kind": "k"}] * 20)))
            db.add(TeamGoalArtifact(
                id="g2", user_id="u1", goal="Corrupt blob",
                checkpoints_json="not json", evidence_json=""))
            db.add(TeamGoalArtifact(
                id="g3", user_id="u2", goal="Foreign",
                checkpoints_json="[]", evidence_json="[]"))
            await db.commit()
            listed = await list_goal_artifacts(db=db, user=user)
            detail = await get_goal_artifact(
                "g1", db=db, user=user)
            return listed, detail

    listed, detail = asyncio.run(run())
    by_id = {a["id"]: a for a in listed["artifacts"]}
    assert set(by_id) == {"g1", "g2"}  # foreign excluded
    assert by_id["g1"]["checkpoint_count"] == 20
    assert by_id["g1"]["evidence_count"] == 20
    assert by_id["g1"]["goal"] == "Ship it"
    assert "checkpoints" not in by_id["g1"]
    assert "evidence" not in by_id["g1"]
    # Corrupt blob counts 0, matching the detail fallback.
    assert by_id["g2"]["checkpoint_count"] == 0
    assert by_id["g2"]["evidence_count"] == 0
    # Detail still whole.
    assert len(detail["checkpoints"]) == 20
    assert len(detail["evidence"]) == 20
    assert len(json.dumps(listed)) < 2000


def test_gateway_alias_batch_one_catalogue(monkeypatch):
    Session = _db()
    from backend import llm

    calls = {"list": 0}

    async def fake_list(db, user_id=None):
        calls["list"] += 1
        return [SimpleNamespace(
            id="mock::m", name="M", provider_id="mock",
            litellm_id="mock/m", context_window=1000)]

    monkeypatch.setattr(llm, "list_models", fake_list)

    async def run():
        async with Session() as db:
            _user(db)
            await db.commit()
            from backend.gateway import (
                GatewayError,
                list_gateway_models,
                validate_alias_targets,
            )

            aliases = {f"a{i}": "mock::m" for i in range(10)}
            await validate_alias_targets(db, "u1", aliases)
            after_aliases = calls["list"]
            try:
                await validate_alias_targets(
                    db, "u1", {"good": "mock::m", "bad": "nope::x"})
                error = None
            except GatewayError as exc:
                error = exc
            models = await list_gateway_models(db, "u1")
            return after_aliases, error, models

    after_aliases, error, models = asyncio.run(run())
    assert after_aliases == 1, calls  # was 10, one per alias
    assert error is not None and "'bad'" in error.message
    assert error.code == "invalid_aliases"
    ids = [m["id"] for m in models]
    assert "mock::m" in ids and "auto" in ids
    # Alias batch (1) + bad batch (1) + model list (1, default
    # derived from the same catalogue — was 2).
    assert calls["list"] == 3, calls


def test_delegated_poll_fingerprint_light_first():
    Session = _db()

    async def run():
        async with Session() as db:
            user = _user(db)
            from backend.api_routes.agents_routes import (
                list_delegated_runs,
            )
            from backend.models import AgentRun

            for i in range(3):
                db.add(AgentRun(
                    id=f"d{i}", user_id="u1", kind="delegated",
                    title=f"Delegated · task {i}", status="error",
                    model="mock::m", error="e" * 5000,
                    steps_json="[]"))
            db.add(AgentRun(
                id="dforeign", user_id="u2", kind="delegated",
                title="Foreign", status="error", model="m",
                error="x", steps_json="[]"))
            await db.commit()
            first = await list_delegated_runs(
                _request(), db=db, current_user=user)
            etag = first.headers["etag"]
            again = await list_delegated_runs(
                _request(etag), db=db, current_user=user)
            plain = await list_delegated_runs(
                None, db=db, current_user=user)
            # A status flip answers the full body in the same poll.
            row = await db.get(AgentRun, "d0")
            row.status = "done"
            row.error = None
            await db.commit()
            changed = await list_delegated_runs(
                _request(etag), db=db, current_user=user)
            return first, again, plain, changed

    first, again, plain, changed = asyncio.run(run())
    assert first.status_code == 200
    body = json.loads(first.body)
    assert len(body["runs"]) == 3  # foreign excluded
    assert body["runs"][0]["error"] == "e" * 5000
    assert again.status_code == 304 and not again.body
    assert len(plain["runs"]) == 3  # plain dict for direct callers
    assert changed.status_code == 200
    changed_body = json.loads(changed.body)
    by_id = {r["id"]: r for r in changed_body["runs"]}
    assert by_id["d0"]["status"] == "done"
    assert by_id["d0"]["error"] is None
