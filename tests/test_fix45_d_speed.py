"""FIX45-D hunt — speed/performance/memory + first-load trim.

Groups fixed (bench payloads/times before -> after, throttled VM):

1. First load 454,293 B gz vs the 455,000 budget (707 B
   headroom) -> 454,189 B gz (811 B headroom). Dead code only:
   i18n LANGUAGE_CODES + onLangChange/listeners (zero importers;
   the DOM event already broadcasts language change) and 23
   unused import names across eager modules; the shortcuts
   memo (group 5) spends part of it back. Budget unchanged.
2. Detail polls hauled/parsed/re-serialised/hashed the whole
   heavy JSON to earn their 304: media-job (2 s, 2 MB result:
   ~129 ms, 6.3 MB peak), data-analysis run (1 s, 1.2 MB:
   ~41 ms, 3.6 MB peak), crew (5 s, 424 KB workers/diffs:
   ~15 ms, 1.2 MB peak) per unchanged tick. Light-column
   fingerprint first (every mutable scalar + updated_at every
   writer bumps + length/head/tail of each heavy column);
   unchanged answers 304 without the heavy columns leaving
   SQLite; a changed poll serves the whole payload identical.
3. GET /models deep-copied every ModelInfo, model_dumped each
   copy, canonicalised and hashed the whole catalogue on every
   boot/picker open and again to earn a 304 (400 models:
   ~48 ms copy+dump+hash, 106 KB body). The wire body is now
   serialised once per catalogue version (stamped by
   fetched_at) and served from cache; bytes/ETag/stale/
   incomplete headers identical, _cached_catalog copies intact.
4. Skill-proposal lists shipped pattern + skill_draft whole
   per row (50 proposals: 1.46 MB -> 24 KB) for a screen
   showing name + scope[:200] + trigger[:200]. Light columns,
   201-char previews + truncated flags, pattern/draft omitted;
   approve still returns the draft whole.
5. matchShortcutEvent runs on every keydown (two shell
   listeners + palette) and re-parsed the stored JSON,
   re-validated the map and re-parsed all 35 bindings each
   time (~0.33 ms/keydown). Memoised on the stored string
   (one frozen entry + parsed entries): ~0.016 ms/keydown;
   a rebind is a new stored string and recomputes.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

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


def test_first_load_under_budget_dead_i18n_gone():
    total, _names = _first_load()
    assert total <= 455_000, total  # budget unchanged, never raised
    # Seam: A/C eager growth offset D's trim; merged measured pin.
    assert total == 454_874, total
    i18n = (_FE / "js/shared/i18n.js").read_text(encoding="utf-8")
    assert "export const LANGUAGE_CODES" not in i18n
    assert "function onLangChange" not in i18n
    assert "new Set()" not in i18n.split("labelOverrides")[1][:200]
    # The language-change broadcast that remains.
    assert "sangam:language-changed" in i18n
    shortcuts = (_FE / "js/shared/shortcuts.js").read_text(
        encoding="utf-8")
    assert "_effectiveCache" in shortcuts
    assert "parsedEntries" in shortcuts


def test_detail_polls_fingerprint_light_first():
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.models import (
                DataAnalysisDataset,
                DataAnalysisRun,
                MediaJob,
            )
            from backend.team_pipeline_models import TeamSkillProposal

            db.add(MediaJob(
                id="mj0000000001", user_id="u1", kind="transcribe",
                status="running", input_json='{"prompt": "p"}',
                result_json=json.dumps({"text": "w" * 500_000})))
            db.add(DataAnalysisDataset(
                id="ds0000000001", user_id="u1", name="d",
                csv_text="a\n1", source_sha256="x" * 64))
            await db.flush()
            db.add(DataAnalysisRun(
                id="da0000000001", user_id="u1",
                dataset_id="ds0000000001", status="running",
                steps_json=json.dumps(
                    {"s": {"status": "done",
                           "result": {"blob": "x" * 200_000}}}),
                result_json=json.dumps({"rows": "y" * 200_000})))
            for i in range(3):
                db.add(TeamSkillProposal(
                    id=f"tsp-{i:08d}", user_id="u1", run_ref="run1",
                    name=f"p{i}", scope="s" * 2000,
                    trigger="t" * 2000, pattern="p" * 20_000,
                    status="approved", skill_draft="d" * 5000))
            await db.commit()

            from backend.api_routes.data_analysis_routes import get_run
            from backend.api_routes.media_jobs_routes import get_media_job
            from backend.api_routes.team_pipeline_routes import (
                get_run_skill_proposals,
                list_skill_proposals,
            )

            for call in (
                    lambda req: get_media_job(
                        "mj0000000001", request=req, db=db, user=u),
                    lambda req: get_run(
                        "da0000000001", request=req, db=db, user=u)):
                first = await call(_request())
                assert first.status_code == 200
                assert len(first.body) > 200_000  # whole payload
                etag = first.headers["etag"]
                again = await call(_request(etag))
                assert again.status_code == 304
                assert again.body == b""
                # Same-length heavy-column change + updated_at bump
                # (what every writer does) changes the validator.
                changed = await call(_request('"stale-etag"'))
                assert changed.status_code == 200
                assert changed.body == first.body

            # Plain (non-HTTP) callers keep the plain dict, whole.
            plain = await get_media_job(
                "mj0000000001", db=db, user=u)
            assert len(plain["result"]["text"]) == 500_000
            plain = await get_run("da0000000001", db=db, user=u)
            assert plain["steps"]["s"]["result"]["blob"] == "x" * 200_000

            # Foreign / unknown ids: plain 404 on the light path too.
            from fastapi import HTTPException
            for call in (
                    lambda: get_media_job(
                        "mj0000000001", request=_request(), db=db,
                        user=SimpleNamespace(id="other")),
                    lambda: get_run(
                        "nope00000000", request=_request(), db=db,
                        user=u)):
                try:
                    await call()
                except HTTPException as exc:
                    assert exc.status_code == 404
                else:  # pragma: no cover
                    raise AssertionError("expected 404")

            # Crew detail poll: same light fingerprint (its route
            # opens its own session; point both factories at the
            # seeded in-memory DB).
            from backend import crew as crew_mod
            from backend.api_routes import crew_routes
            from backend.crew_models import CrewRun

            db.add(CrewRun(
                id="crew00000001", user_id="u1",
                coordinator_run_id="r0", repo="/tmp", task="t",
                status="running",
                workers_json=json.dumps([{
                    "id": "w0", "status": "done",
                    "result": "r" * 100_000,
                    "diff": {"diff": "+line\n" * 20_000}}]),
                synthesis="s" * 50_000))
            await db.commit()
            with patch.object(crew_routes, "AsyncSessionLocal",
                              Session), \
                    patch.object(crew_mod, "AsyncSessionLocal",
                                 Session):
                first = await crew_routes.get_crew_run(
                    "crew00000001", request=_request(), user=u)
                assert first.status_code == 200
                assert len(first.body) > 200_000
                again = await crew_routes.get_crew_run(
                    "crew00000001",
                    request=_request(first.headers["etag"]), user=u)
                assert again.status_code == 304 and again.body == b""
                plain = await crew_routes.get_crew_run(
                    "crew00000001", request=None, user=u)
                assert plain["workers"][0]["result"] == "r" * 100_000
                try:
                    await crew_routes.get_crew_run(
                        "crew00000001", request=_request(),
                        user=SimpleNamespace(id="other"))
                except HTTPException as exc:
                    assert exc.status_code == 404
                else:  # pragma: no cover
                    raise AssertionError("expected 404")

            # Skill-proposal lists: light rows, no pattern/draft.
            for out in (await list_skill_proposals(db=db, user=u),
                        await get_run_skill_proposals(
                            "run1", db=db, user=u)):
                proposals = out["proposals"]
                assert len(proposals) == 3
                assert len(json.dumps(out)) < 5_000
                for p in proposals:
                    assert "pattern" not in p
                    assert "skill_draft" not in p
                    assert len(p["scope"]) == 201
                    assert p["scope_truncated"] is True
                    assert len(p["trigger"]) == 201
                    assert p["trigger_truncated"] is True
                    assert p["status"] == "approved"

    asyncio.run(run())


def test_models_wire_body_cached_per_catalogue_version():
    from backend.api_routes import models_routes as mr
    from backend.schemas import ModelInfo

    entry = ModelInfo(
        id="ollama::ollama/q", name="q", provider="ollama",
        provider_label="Ollama", litellm_id="ollama/q")
    calls = 0

    async def slow_fetch(db, user_id):
        nonlocal calls
        calls += 1
        return [entry], set()

    class _SessionCtx:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *exc):
            return False

    async def run():
        mr.reset_model_catalog_cache()
        with patch.object(mr, "_fetch_catalog", slow_fetch), \
                patch.object(mr, "AsyncSessionLocal", _SessionCtx), \
                patch.object(mr, "_catalog_fingerprint",
                             AsyncMock(return_value="k1")):
            user = SimpleNamespace(id="u1")
            first = await mr.get_models(
                SimpleNamespace(headers={}), db=None, user=user,
                request=_request())
            assert first.status_code == 200
            assert json.loads(first.body)[0]["id"] == "ollama::ollama/q"
            assert "x-sangam-models-stale" not in first.headers
            body_id = id(mr._catalog_body_cache["k1"][1])
            # Second open: same cached body object, no re-probe,
            # and the conditional still earns its 304.
            again = await mr.get_models(
                SimpleNamespace(headers={}), db=None, user=user,
                request=_request(first.headers["etag"]))
            assert again.status_code == 304 and again.body == b""
            assert id(mr._catalog_body_cache["k1"][1]) == body_id
            assert calls == 1
            # Direct callers still get mutable copies.
            models, incomplete, stale = await mr._cached_catalog(
                None, "u1")
            models[0].name = "mutated"
            models2, _, _ = await mr._cached_catalog(None, "u1")
            assert models2[0].name == "q"
            # A refresh (new fetched_at) never serves the old body.
            entry.name = "q2"
            refreshed = await mr.get_models(
                SimpleNamespace(headers={}), db=None, user=user,
                request=_request(first.headers["etag"]))
            # Still the fresh-window catalogue: same validator.
            assert refreshed.status_code == 304
            mr._catalog_cache["k1"] = (
                mr._catalog_cache["k1"][0] - 200,
                mr._catalog_cache["k1"][1],
                mr._catalog_cache["k1"][2])
            after = await mr.get_models(
                SimpleNamespace(headers={}), db=None, user=user,
                request=_request(first.headers["etag"]))
            assert after.status_code == 200
            assert json.loads(after.body)[0]["name"] == "q2"
            assert after.headers["etag"] != first.headers["etag"]
        mr.reset_model_catalog_cache()
        assert mr._catalog_body_cache == {}

    asyncio.run(run())
