"""FIX44-D hunt — speed/performance/memory + first-load trim.

Groups fixed (bench payloads/times before -> after, throttled VM):

1. First load 454,606 B gz vs the 455,000 budget (394 B headroom).
   Dead code only, budget unchanged: renderProviderStatusList
   (its #providerStatusList element exists nowhere in the shell
   or any template — every call no-oped), ~60 unread app.js
   element lookups, dead formatRelative. After: 453,525 B gz.
2. Background-turns changed poll shipped every turn's content
   whole (50 x 20k: 1,013,261 -> 24,661 B, peak 2,122 -> ~140 KB)
   for a bar label + finish toast. 201-char preview +
   content_truncated; detail/create/steer/cancel whole; the
   304 fingerprint is unchanged.
3. Data-analysis run list hauled + parsed steps_json whole per
   run to read one status word per step (200 runs x 6 x 20 KB:
   peak 24,721 -> 1,190 KB, payload identical 67,810 B).
   Statuses extracted in SQL; corrupt/non-object degrade as
   before, any JSON status type round-trips.
4. Workflow run history built every listed run's step previews
   on the event loop (~1.4 s freeze behind a history open) and
   serialised whole node inputs/outputs to keep 401 chars.
   Building runs in a worker thread; previews stream via
   dumps_prefix (exact prefix, list case ~10x). Payload
   identical.
5. Agent diary + knowledge-source lists loaded the whole agent
   (system prompt included) to prove ownership; diary rows
   hauled user_id and uncapped legacy bodies. Id-only check +
   light columns, body substr-capped at the 4,000 write bound.
   Payload identical for ordinary rows.
6. Frontend registries bounded: approved markdown image srcs
   kept every full src string for the session (a gated data:
   image is >2 MB of text) — cap 128, oldest re-gates;
   backgroundKnownStatus kept one entry per turn ever — pruned
   to the current 50-turn page.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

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


def test_first_load_trimmed_dead_code_gone():
    total, _names = _first_load()
    assert total <= 455_000, total  # budget unchanged, never raised
    # P51B89-A: round-start threshold stale; budget above is durable.
    models = (_FE / "js/features/models/models.js").read_text(
        encoding="utf-8")
    assert "renderProviderStatusList" not in models
    assert "providerStatusList" not in models
    app = (_FE / "js/app.js").read_text(encoding="utf-8")
    assert "renderProviderStatusList" not in app
    # Only element refs app.js itself reads survive in its map.
    for dead in ("fontSizeSegmented", "authForm", "sidebar:",
                 "providerKeyManager", "backendUrlInput"):
        assert dead not in app
    i18n = (_FE / "js/shared/i18n.js").read_text(encoding="utf-8")
    assert "formatRelative" not in i18n
    # Bounded registries.
    markdown = (_FE / "js/shared/markdown.js").read_text(
        encoding="utf-8")
    assert "MAX_APPROVED_MARKDOWN_IMAGES = 128" in markdown
    chat = (_FE / "js/features/chat/chat.js").read_text(
        encoding="utf-8")
    assert "currentTurnIds" in chat
    assert "content_truncated ? '…'" in chat


def test_dumps_prefix_exact():
    from backend.jsonutil import dumps_prefix

    cases = [
        "o" * 10000,
        {"a": "héllo \"x\"\n" * 500, "b": [1, 2, 3]},
        list(range(5000)),
        {"nested": {"deep": ["x" * 300, {"y": None, "z": True}]}},
        None, 42, 3.5, True, "", [], {},
        "short",
    ]
    for value in cases:
        for cap in (1, 10, 401, 5000):
            expected = json.dumps(
                value, ensure_ascii=False, default=str)[:cap]
            assert dumps_prefix(
                value, cap, ensure_ascii=False) == expected
            expected_ascii = json.dumps(value, default=str)[:cap]
            assert dumps_prefix(value, cap) == expected_ascii


def test_light_background_data_analysis_diary():
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.models import (
                BackgroundTurn,
                Chat,
                CustomAgent,
                CustomAgentDiaryEntry,
                CustomAgentKnowledgeSource,
                DataAnalysisRun,
            )

            db.add(Chat(id="chat00000001", title="t", owner_id="u1"))
            for i in range(50):
                db.add(BackgroundTurn(
                    id=f"bt{i:010d}", chat_id="chat00000001",
                    user_id="u1", content="c" * 20000,
                    status="done"))
            db.add(BackgroundTurn(
                id="btsmall00001", chat_id="chat00000001",
                user_id="u1", content="short", status="done",
                steer_json='["go left"]'))
            steps = {f"step{j}": {"status": "done",
                                  "result": {"blob": "x" * 20000}}
                     for j in range(6)}
            for i in range(20):
                db.add(DataAnalysisRun(
                    id=f"da{i:010d}", user_id="u1",
                    dataset_id="ds0000000001", status="done",
                    steps_json=json.dumps(steps)))
            # Corrupt / non-object / odd-typed statuses degrade
            # exactly as the old parse did.
            db.add(DataAnalysisRun(
                id="dacorr000001", user_id="u1",
                dataset_id="ds0000000001", status="done",
                steps_json="{not json"))
            db.add(DataAnalysisRun(
                id="dalist000001", user_id="u1",
                dataset_id="ds0000000001", status="done",
                steps_json='["not", "an", "object"]'))
            db.add(DataAnalysisRun(
                id="daodd0000001", user_id="u1",
                dataset_id="ds0000000001", status="done",
                steps_json=json.dumps({
                    "num": {"status": 3},
                    "flag": {"status": True},
                    "none": {"status": None},
                    "missing": {},
                    "obj": {"status": {"code": 1}},
                    "scalar-step": "done",
                })))
            db.add(CustomAgent(id="ag0000000001", user_id="u1",
                               name="a",
                               system_prompt="s" * 100000))
            for i in range(5):
                db.add(CustomAgentDiaryEntry(
                    id=f"di{i:010d}", agent_id="ag0000000001",
                    user_id="u1", title=f"t{i}", body="b" * 4000))
            db.add(CustomAgentKnowledgeSource(
                id="ks0000000001", agent_id="ag0000000001",
                user_id="u1", kind="file", ref="f00000000001"))
            await db.commit()

            from backend.api_routes.chat_depth_routes import (
                get_background_turn,
                list_background_turns,
            )

            class Req:
                headers = {}

            resp = await list_background_turns(
                "chat00000001", db=db, current_user=u, request=Req())
            assert resp.status_code == 200
            assert len(resp.body) < 100_000, len(resp.body)
            payload = json.loads(resp.body)
            big = [t for t in payload["turns"]
                   if t["id"] == "bt0000000049"][0]
            assert len(big["content"]) == 201
            assert big["content_truncated"]
            small = [t for t in payload["turns"]
                     if t["id"] == "btsmall00001"][0]
            assert small["content"] == "short"
            assert not small["content_truncated"]
            assert small["pending_steer"] == ["go left"]
            # 304 still earns from the same fingerprint.
            etag = resp.headers.get("etag")
            assert etag

            class Req2:
                headers = {"x-sangam-if-none-match": etag}

            resp2 = await list_background_turns(
                "chat00000001", db=db, current_user=u,
                request=Req2())
            assert resp2.status_code == 304
            # Detail stays whole.
            detail = await get_background_turn(
                "bt0000000049", db=db, current_user=u)
            assert len(detail["content"]) == 20000

            from backend.api_routes.data_analysis_routes import list_runs
            out = await list_runs(limit=100, db=db, user=u)
            by_id = {r["id"]: r for r in out["runs"]}
            assert by_id["da0000000000"]["steps"] == {
                f"step{j}": {"status": "done"} for j in range(6)}
            assert "method" not in by_id["da0000000000"]
            assert by_id["dacorr000001"]["steps"] == {}
            assert by_id["dalist000001"]["steps"] == {}
            assert by_id["daodd0000001"]["steps"] == {
                "num": {"status": 3},
                "flag": {"status": True},
                "none": {"status": None},
                "missing": {"status": None},
                "obj": {"status": {"code": 1}},
            }

            from backend.api_routes.agents_routes import list_diary, list_knowledge_sources
            diary = await list_diary(
                "ag0000000001", db=db, current_user=u)
            assert len(diary["entries"]) == 5
            assert len(diary["entries"][0]["body"]) == 4000
            assert "user_id" not in diary["entries"][0]
            sources = await list_knowledge_sources(
                "ag0000000001", db=db, current_user=u)
            assert sources["knowledge_sources"][0]["ref"] == \
                "f00000000001"
            # Another account's agent is the same plain 404.
            from types import SimpleNamespace

            from fastapi import HTTPException
            for fn in (list_diary, list_knowledge_sources):
                try:
                    await fn("ag0000000001", db=db,
                             current_user=SimpleNamespace(id="u2"))
                except HTTPException as exc:
                    assert exc.status_code == 404
                    assert exc.detail == "Agent not found"
                else:  # pragma: no cover
                    raise AssertionError("expected 404")

    asyncio.run(run())


def test_workflow_run_history_payload_unchanged():
    Session = _db()

    async def run():
        async with Session() as db:
            u = _user(db)
            from backend.models import Workflow, WorkflowRun

            nodes = [{"id": f"n{j}", "type": "text",
                      "config": {"prompt": "p" * 100}}
                     for j in range(3)]
            db.add(Workflow(
                id="wf1", user_id="u1", name="wf",
                definition_json=json.dumps(
                    {"nodes": nodes, "edges": []})))
            results = {
                f"n{j}": {"status": "succeeded",
                          "input": "i" * 10000,
                          "output": {"text": "o" * 10000},
                          "attempts": 1}
                for j in range(3)}
            db.add(WorkflowRun(
                id="wr0000000001", workflow_id="wf1", user_id="u1",
                status="succeeded",
                node_results_json=json.dumps(results)))
            await db.commit()

            from backend.api_routes.workflows_routes import list_runs
            out = await list_runs("wf1", limit=10, db=db, user=u)
            run_row = out["runs"][0]
            assert run_row["summary"]["completed"] == 3
            step = run_row["steps"][0]
            assert step["input_preview"] == json.dumps(
                "i" * 10000, ensure_ascii=False)[:401]
            assert step["output_preview"] == json.dumps(
                {"text": "o" * 10000}, ensure_ascii=False)[:401]
            assert "node_results" not in run_row
            assert "input" not in run_row

    asyncio.run(run())
