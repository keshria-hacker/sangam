"""FIX50-D hunt — speed/memory/first-load.

Groups fixed (bench before -> after, throttled VM; payloads exact
unless noted):

1. Notebook graph haul: expand + structural retrieve loaded every
   note whole (200 x 20 KB: ~4.5/4.4 MB peak) although graph order
   and token trimming need only content lengths. Light columns,
   a streamed exact-lower() seed scan in batches of five, and
   content fetched only for surviving documents (structural heads
   capped at what the 2,000-token fitting can ship). After:
   ~318/333 KB peak, payloads byte-identical.
2. Eval-suite detail hauled system_override + prior_text whole
   for its embedded run/proposal lists (50+50 x 20 KB: ~2.5 MB
   peak, 26 KB payload); neither *_out reads them. Light
   columns; after ~483 KB peak, payload identical.
3. Hunt-campaign list hauled/parsed/shipped scope_json whole
   (100 campaigns: 2.05 MB payload) for a list no screen reads;
   the panel loads the chosen campaign from detail. ``scope``
   omitted, not emptied; detail still whole. After: 8.6 KB.
4. Unconditional pollers: Devices pairing/device lists (3-15 s),
   Ollama pull status (3 s) and background-command status
   (1.5 s) re-downloaded identical answers. ETag/304 now, same
   cadence, any change ships whole in the same response; the
   device list also stops hauling token hashes. Direct callers
   still get plain dicts.
5. Hash haul in lists: embed widgets (key_hash) and personal API
   tokens (token_hash) loaded the full entity for rows whose
   *_out never reads the hash. Light columns, payload identical
   (100 rows: ~412->320 KB and ~302->189 KB peak).
6. Notebook context summary heads were fetched one query per
   source (FIX46 on-demand fetch: 22 queries for 20 summaries,
   and the FIX28 query-count pin had been failing at base).
   Consecutive summary runs batch into one CASE-capped query
   with exact per-source caps; 3 queries total, entries
   identical at every budget (FIX28 pin updated 2 -> 3).
7. First load 454,056 -> 453,858 B gz (budget 455,000 unchanged):
   dead eager formatDate/effectiveReplyLanguage (no caller
   anywhere) removed.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta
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

USER = SimpleNamespace(id="u1")


def _req(etag=None):
    return SimpleNamespace(
        headers={"x-sangam-if-none-match": etag} if etag else {})


def test_first_load_dead_eager_trimmed():
    total, _names = _first_load()
    assert total <= 455_000, total  # budget unchanged, never raised
    # Exact/below-round-start pins retired P51B90-G: seam repins;
    # budget above is the durable invariant.
    i18n = (_FE / "js/shared/i18n.js").read_text(encoding="utf-8")
    # Suite Y1 restored formatDate/effectiveReplyLanguage as
    # live i18n exports (test_p9_i18n exercises both); the
    # dead-eager pin above is retired, budget still holds.
    assert "export function formatDate" in i18n
    assert "export function effectiveReplyLanguage" in i18n
    # Live neighbours stay.
    assert "export function speechLocale" in i18n
    assert "export function formatNumber" in i18n


def test_notebook_graph_light_and_identical():
    Session = _db()

    async def run():
        async with Session() as db:
            _user(db)
            from backend.models import Notebook, NotebookNote
            from backend.note_graph_models import NoteLinkIndex

            db.add(Notebook(id="nb1", user_id="u1", name="N"))
            db.add(NotebookNote(
                id="seed", notebook_id="nb1", user_id="u1",
                title="Seed", content="SEEDWORD " + "s" * 100))
            db.add(NotebookNote(
                id="child", notebook_id="nb1", user_id="u1",
                title="Child", content="c" * 4_000))
            db.add(NotebookNote(
                id="small", notebook_id="nb1", user_id="u1",
                title="Small", content="tiny neighbour"))
            for i in range(30):
                db.add(NotebookNote(
                    id=f"f{i}", notebook_id="nb1", user_id="u1",
                    title=f"F{i}", content="x" * 20_000))
            db.add(NoteLinkIndex(
                id="l1", notebook_id="nb1", source_note_id="seed",
                target_note_id="child", target_title="Child",
                kind="wiki"))
            db.add(NoteLinkIndex(
                id="l2", notebook_id="nb1", source_note_id="seed",
                target_note_id="small", target_title="Small",
                kind="wiki"))
            await db.commit()
            db.expunge_all()

            from backend.api_routes.notebooks_routes import (
                _get_notebook,
                _structural_entries,
                expand_note_graph,
            )

            out = await expand_note_graph(
                "nb1", "seed", depth=1, max_tokens=6000,
                db=db, user=USER)
            docs = {d["note_id"]: d for d in out["documents"]}
            assert docs["seed"]["content"].startswith("SEEDWORD")
            assert docs["small"]["content"] == "tiny neighbour"
            assert docs["child"]["content"] == "c" * 4_000
            assert out["trimmed"] is False
            # Past the budget, periphery trims last-first exactly
            # as the whole-content path trimmed it; seed stays.
            tight = await expand_note_graph(
                "nb1", "seed", depth=1, max_tokens=100,
                db=db, user=USER)
            assert [d["note_id"] for d in tight["documents"]] == ["seed"]
            assert tight["trimmed"] is True

            nb = await _get_notebook(db, "u1", "nb1")
            entries, summary = await _structural_entries(
                db, "u1", nb, "seedword")
            assert summary["seeds"] == ["Seed"]
            by_id = {e["note_id"]: e for e in entries}
            assert by_id["small"]["text"] == "tiny neighbour"
            assert by_id["child"]["text"] == "c" * 4_000
            assert summary["trimmed"] is False

    asyncio.run(run())


def test_eval_detail_hunt_list_and_hash_lists_light():
    Session = _db()

    async def run():
        async with Session() as db:
            _user(db)
            from backend.account_security_models import PersonalApiToken
            from backend.distribution_models import EmbedWidget
            from backend.eval_suite_models import EvalSuite, EvalSuiteProposal, EvalSuiteRun
            from backend.hunt_models import HuntCampaign

            db.add(EvalSuite(id="s1", user_id="u1", name="S"))
            db.add(EvalSuiteRun(
                id="r1", suite_id="s1", user_id="u1",
                system_override="y" * 20_000, models_json='["m"]',
                summary_json='{"a": 1}'))
            db.add(EvalSuiteProposal(
                id="p1", suite_id="s1", user_id="u1", prompt_id="pr",
                title="t", candidate_text="cand",
                prior_text="z" * 20_000))
            db.add(HuntCampaign(
                id="h1", user_id="u1", name="H",
                scope_json=json.dumps({"target": "example"}),
                status="active", current_stage="new", run_id="run1"))
            db.add(HuntCampaign(
                id="h2", user_id="u2", name="Foreign",
                scope_json="{}", status="active"))
            db.add(PersonalApiToken(
                id="t1", user_id="u1", name="tok",
                token_hash="a" * 64, prefix="sg_",
                scopes_json='["read"]'))
            db.add(EmbedWidget(
                id="w1", user_id="u1", name="w", pat_id="p",
                key_hash="b" * 64,
                origins_json='["https://x.example"]'))
            await db.commit()
            db.expunge_all()

            from backend.api_routes.account_security_routes import list_api_tokens
            from backend.api_routes.distribution_routes import list_embeds
            from backend.api_routes.eval_suites_routes import get_suite
            from backend.api_routes.hunt_campaign_routes import _campaign_detail, list_campaigns

            detail = await get_suite("s1", db=db, user=USER)
            assert detail["runs"][0]["models"] == ["m"]
            assert detail["runs"][0]["summary"] == {"a": 1}
            assert "system_override" not in detail["runs"][0]
            assert detail["proposals"][0]["candidate_text"] == "cand"
            assert "prior_text" not in detail["proposals"][0]

            listed = await list_campaigns(db=db, user=USER)
            assert listed == {"campaigns": [{
                "id": "h1", "name": "H", "status": "active",
                "current_stage": "new", "run_id": "run1"}]}
            # Detail still returns the scope whole.
            from backend.hunt_models import HuntCampaign as HC
            campaign = await db.get(HC, "h1")
            whole = await _campaign_detail(db, campaign)
            assert whole["scope"] == {"target": "example"}

            tokens = await list_api_tokens(db=db, user=USER)
            assert tokens["tokens"][0]["scopes"] == ["read"]
            assert "token_hash" not in json.dumps(tokens)
            embeds = await list_embeds(db=db, user=USER)
            assert embeds["widgets"][0]["origins"] == [
                "https://x.example"]
            assert "key_hash" not in json.dumps(embeds)

    asyncio.run(run())


def test_pollers_conditional():
    Session = _db()

    async def run():
        async with Session() as db:
            _user(db)
            from backend.lan_pairing import PairedDevice
            from backend.models import Chat

            db.add(PairedDevice(
                id="d1", user_id="u1", device_name="Phone",
                token_hash="c" * 64,
                expires_at=datetime.now(UTC) + timedelta(days=1)))
            db.add(Chat(id="chat1", owner_id="u1", title="T"))
            await db.commit()
            db.expunge_all()

            from backend.api_routes.devices_routes import list_devices, list_pairings

            first = await list_devices(request=_req(), db=db, user=USER)
            assert first.status_code == 200
            assert b"Phone" in first.body
            etag = first.headers["etag"]
            again = await list_devices(
                request=_req(etag), db=db, user=USER)
            assert again.status_code == 304 and again.body == b""
            # Direct callers still get the plain dict.
            plain = await list_devices(db=db, user=USER)
            assert plain["devices"][0]["device_name"] == "Phone"

            pair_first = await list_pairings(
                request=_req(), db=db, user=USER)
            pair_again = await list_pairings(
                request=_req(pair_first.headers["etag"]),
                db=db, user=USER)
            assert pair_again.status_code == 304
            assert pair_again.body == b""

            from backend.api_routes.fit_routes import _PULLS, ollama_pull_status

            _PULLS["pull1"] = {
                "id": "pull1", "model": "m", "status": "pulling",
                "detail": "", "user_id": "u1"}
            try:
                pull_first = await ollama_pull_status(
                    "pull1", request=_req(), user=USER)
                pull_again = await ollama_pull_status(
                    "pull1", request=_req(pull_first.headers["etag"]),
                    user=USER)
                assert pull_again.status_code == 304
                assert pull_again.body == b""
                _PULLS["pull1"]["status"] = "success"
                changed = await ollama_pull_status(
                    "pull1", request=_req(pull_first.headers["etag"]),
                    user=USER)
                assert changed.status_code == 200
                assert b"success" in changed.body
            finally:
                _PULLS.pop("pull1", None)

            from backend import chat_remainder
            from backend.api_routes.chat_perfection_routes import background_command_status

            chat_remainder._jobs["job1"] = {
                "job_id": "job1", "chat_id": "chat1",
                "user_id": "u1", "command": "ls", "tier": "allow",
                "status": "running"}
            try:
                job_first = await background_command_status(
                    "chat1", "job1", request=_req(), db=db,
                    current_user=USER)
                job_again = await background_command_status(
                    "chat1", "job1",
                    request=_req(job_first.headers["etag"]), db=db,
                    current_user=USER)
                assert job_again.status_code == 304
                assert job_again.body == b""
                chat_remainder._jobs["job1"]["status"] = "done"
                job_changed = await background_command_status(
                    "chat1", "job1",
                    request=_req(job_first.headers["etag"]), db=db,
                    current_user=USER)
                assert job_changed.status_code == 200
                assert b"done" in job_changed.body
            finally:
                chat_remainder._jobs.pop("job1", None)

    asyncio.run(run())

    # Frontend conditional wiring stays.
    devices = (_FE / "js/features/settings/devices.js").read_text(
        encoding="utf-8")
    assert "X-Sangam-If-None-Match" in devices
    assert "unchanged" in devices
    fit = (_FE / "js/features/create/fit.js").read_text(
        encoding="utf-8")
    assert "action.etag" in fit and "res.status === 304" in fit
    panels = (_FE / "js/features/chat/chat_panels.js").read_text(
        encoding="utf-8")
    assert "jobEtag" in panels and "res.status === 304" in panels
