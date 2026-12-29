"""FIX32-C hunt — speed/performance/memory.

7 defect groups fixed:

1. Count-from-subquery totals (quick notes, email messages +
   drafts, goals, goal/project/all tasks, life entries, runs):
   the count selected every column — email body_text/headers_json
   included — for every matching row just to count them. Count
   now runs on the same FROM/WHERE with only count(*).
2. Research job list hauled report_md + six JSON blobs per job
   for id/question/status. Light columns; search still matches
   report/learnings/sources inside SQLite.
3. All-notes list hauled full note content to slice a 240-char
   preview in Python. substr in SQL; count light too.
4. Media history hauled/parsed input+result JSON whole and
   shipped the result; the screen reads kind/status/title.
   Title fields extracted in SQL, result {} (owned precedent).
5. Pending-approvals inbox shipped whole tool args; the UI
   renders slice(0, 300) + ellipsis. substr(..., 301) in SQL.
6. Podcast list hauled/parsed/shipped source_text + profile/
   speakers/script for a picker that reads id/title and loads
   the chosen episode from the detail route. Light list.
7. Suggestions hydrated whole WorkflowRun/EvalTask/Task
   entities (node results, eval prompts, descriptions) for a
   handful of fields. Light columns, identical output.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

USER = SimpleNamespace(id="u1")
BIG = "x" * 5000
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)


def _db():
    import importlib
    import pkgutil

    import backend
    import backend.agent_approval_models  # noqa: F401
    import backend.email_models  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.hooks  # noqa: F401
    import backend.models  # noqa: F401
    import backend.polish_models  # noqa: F401
    import backend.research.deep_research_models  # noqa: F401

    for mod in pkgutil.iter_modules(backend.__path__):
        if mod.name.endswith("_models"):
            importlib.import_module(f"backend.{mod.name}")
    from backend.database import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    seen = {"n": 0, "statements": []}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context,  # noqa: PLR0917
               executemany):
        seen["n"] += 1
        seen["statements"].append(statement)

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    maker = async_sessionmaker(engine, class_=AsyncSession,
                               expire_on_commit=False)
    _reset(seen)
    return maker, seen


def _reset(seen):
    seen["n"] = 0
    seen["statements"].clear()


def _selects(seen, table):
    return [s for s in seen["statements"]
            if s.lstrip().upper().startswith("SELECT") and table in s]


# ------------------------------------------------- 1 count-only totals
def test_count_totals_select_no_heavy_columns():
    from backend.api_routes.deferred_routes import list_notes
    from backend.api_routes.email_routes import list_email_messages
    from backend.email_models import EmailMessageRow
    from backend.quick_note_models import QuickNote

    maker, seen = _db()

    async def run():
        async with maker() as db:
            for i in range(3):
                db.add(EmailMessageRow(
                    id=f"em{i}", user_id="u1", account_id="a1", uid=i,
                    subject=f"S{i}", body_text=BIG, headers_json=BIG,
                    date_at=NOW + timedelta(seconds=i),
                    created_at=NOW))
                db.add(QuickNote(
                    id=f"qn{i}", user_id="u1", title=f"N{i}", body=BIG,
                    created_at=NOW, updated_at=NOW))
            db.add(EmailMessageRow(
                id="emx", user_id="u2", account_id="a1", uid=9,
                subject="other", body_text=BIG, headers_json=BIG))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_email_messages(empty_request(), db=db, user=USER)
            notes = await list_notes(db=db, user=USER)
        assert out["total"] == 3 and len(out["messages"]) == 3
        assert notes["total"] == 3 and len(notes["notes"]) == 3
        counts = [s for s in seen["statements"] if "count(*)" in s]
        assert len(counts) == 2
        for stmt in counts:
            assert "body_text" not in stmt
            assert "headers_json" not in stmt
            assert "quick_notes.body" not in stmt
            assert stmt.startswith("SELECT count(*) AS count_1")

    asyncio.run(run())


# ------------------------------------------------------ 2 research list
def test_research_list_light_and_search_still_matches_report():
    from backend.api_routes.memory_research_routes import list_research_jobs
    from backend.research.deep_research_models import ResearchJob

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(ResearchJob(
                id="rj1", user_id="u1", question="Why?", status="done",
                report_md="needle " + BIG, plan_json=BIG,
                sources_json=BIG, learnings_json=BIG,
                created_at=NOW, updated_at=NOW))
            db.add(ResearchJob(
                id="rj2", user_id="u1", question="Other", status="planned",
                report_md=BIG, created_at=NOW,
                updated_at=NOW + timedelta(seconds=1)))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_research_jobs(db=db, user=USER)
            found = await list_research_jobs(q="needle", db=db, user=USER)
        assert [j["id"] for j in out["jobs"]] == ["rj2", "rj1"]
        assert out["jobs"][1] == {"id": "rj1", "question": "Why?",
                                  "status": "done"}
        assert out["total"] == 2 and found["total"] == 1
        assert found["jobs"][0]["id"] == "rj1"
        assert BIG not in json.dumps(out)
        plain = _selects(seen, "research_jobs")[0]
        assert "report_md" not in plain and "plan_json" not in plain

    asyncio.run(run())


# ---------------------------------------------------------- 3 notes list
def test_all_notes_preview_capped_in_sql():
    from backend.api_routes.notebooks_routes import list_all_notes
    from backend.models import Notebook, NotebookNote

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(Notebook(id="nb1", user_id="u1", name="NB"))
            db.add(NotebookNote(
                id="nn1", notebook_id="nb1", user_id="u1", title="T",
                content="needle " + BIG, created_at=NOW))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_all_notes(q=None, limit=100, offset=0,
                                       db=db, user=USER)
            found = await list_all_notes(q="needle", limit=100, offset=0,
                                         db=db, user=USER)
        note = out["notes"][0]
        assert note["preview"] == ("needle " + BIG)[:240]
        assert note["notebook_name"] == "NB" and out["total"] == 1
        assert found["total"] == 1
        scan = _selects(seen, "notebook_notes")[1]  # after the count
        assert "substr(notebook_notes.content" in scan
        assert "notebook_notes.content AS" not in scan

    asyncio.run(run())


# ------------------------------------------------------- 4 media history
def test_media_history_title_only_result_omitted():
    from backend.api_routes.conn2_routes import media_history
    from backend.models import MediaJob

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(MediaJob(
                id="m1", user_id="u1", kind="image", status="succeeded",
                input_json=json.dumps({"prompt": "hello " + BIG}),
                result_json=json.dumps({"blob": BIG}),
                created_at=NOW, updated_at=NOW))
            db.add(MediaJob(
                id="m2", user_id="u1", kind="tts", status="failed",
                error="nope", input_json="{corrupt",
                result_json=json.dumps({"blob": BIG}),
                created_at=NOW + timedelta(seconds=1), updated_at=NOW))
            db.add(MediaJob(
                id="m3", user_id="u1", kind="image", status="succeeded",
                input_json=json.dumps({"prompt": 42}),
                result_json="{}",
                created_at=NOW + timedelta(seconds=2), updated_at=NOW))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await media_history(offset=0, q="", limit=100, db=db, user=USER)
            found = await media_history(offset=0, q="hello", limit=100,
                                        db=db, user=USER)
        items = {i["id"]: i for i in out["items"]}
        assert items["m1"]["title"] == ("hello " + BIG)[:160]
        assert items["m1"]["result"] == {}
        assert items["m2"]["title"] == "tts"  # corrupt input -> kind
        assert items["m2"]["error"] == "nope"
        assert items["m3"]["title"] == "42"  # str() semantics kept
        assert [i["id"] for i in found["items"]] == ["m1"]
        assert BIG not in json.dumps(out)
        scan = _selects(seen, "media_jobs")[0]
        assert "media_jobs.result_json" not in scan
        assert "media_jobs.input_json AS" not in scan

    asyncio.run(run())


# ---------------------------------------------------- 5 approvals inbox
def test_pending_approvals_args_capped_301():
    from backend.agent_approval_models import AgentApproval
    from backend.api_routes.run_guardrails_routes import (
        list_pending_approvals,
    )
    from backend.models import AgentRun

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(AgentRun(id="ar1", user_id="u1", kind="agent",
                            title="Run", status="done", steps_json=BIG,
                            created_at=NOW))
            db.add(AgentApproval(
                id="ap1", run_id="ar1", tool="shell",
                args_json=json.dumps({"cmd": BIG}), status="pending",
                created_at=NOW))
            db.add(AgentApproval(
                id="ap2", run_id="ar1", tool="read",
                args_json='{"cmd": "ls"}', status="pending",
                created_at=NOW + timedelta(seconds=1)))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_pending_approvals(request=None, db=db,
                                               user=USER)
        approvals = {a["id"]: a for a in out["approvals"]}
        # UI renders slice(0, 300) + ellipsis when longer: identical.
        assert approvals["ap1"]["args_summary"] == \
            json.dumps({"cmd": BIG})[:301]
        assert approvals["ap2"]["args_summary"] == '{"cmd": "ls"}'
        assert BIG not in json.dumps(out)
        scan = _selects(seen, "agent_approvals")[0]
        assert "substr(agent_approvals.args_json" in scan

    asyncio.run(run())


# -------------------------------------------------------- 6 podcast list
def test_podcast_list_light_detail_whole():
    from backend.api_routes.polish_routes import get_podcast, list_podcasts
    from backend.polish_models import PodcastEpisode

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(PodcastEpisode(
                id="pod1", user_id="u1", title="Ep", topic="t",
                source_text=BIG, profile_json=json.dumps({"x": BIG}),
                speakers_json=json.dumps([{"name": "A", "x": BIG}]),
                script_json=json.dumps([{"speaker": "A", "text": BIG}]),
                script_source="manual", status="scripted",
                created_at=NOW, updated_at=NOW))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_podcasts(db=db, user=USER)
            detail = await get_podcast("pod1", db=db, user=USER)
        ep = out["episodes"][0]
        assert ep["title"] == "Ep" and ep["status"] == "scripted"
        for field in ("source_text", "profile", "speakers", "script"):
            assert field not in ep
        assert BIG not in json.dumps(out)
        assert detail["source_text"] == BIG
        assert detail["script"][0]["text"] == BIG
        scan = _selects(seen, "podcast_episodes")[0]
        assert "script_json" not in scan and "source_text" not in scan

    asyncio.run(run())


# --------------------------------------------------------- 7 suggestions
def test_suggestions_light_columns_identical_output():
    from backend.goal_models import Task
    from backend.models import EvalTask, Workflow, WorkflowRun
    from backend.suggestions import compute_suggestions

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(Workflow(id="wf1", user_id="u1", name="Flow",
                            definition_json=BIG))
            db.add(WorkflowRun(
                id="wr1", workflow_id="wf1", user_id="u1",
                status="failed", error="boom", input_json=BIG,
                output_json=BIG, node_results_json=BIG, started_at=NOW))
            db.add(EvalTask(id="et1", user_id="u1", name="Eval",
                            prompt=BIG, approved=False, created_at=NOW))
            db.add(Task(id="tk1", user_id="u1", title="Do it",
                        description=BIG, status="todo",
                        created_at=NOW, updated_at=NOW))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await compute_suggestions(db, "u1")
        assert [i["kind"] for i in out] == [
            "workflow_attention", "eval_awaiting_approval", "task_open"]
        assert out[0]["title"] == "Workflow “Flow” needs attention"
        assert "boom" in out[0]["detail"]
        assert out[2]["title"] == "Do it"
        assert BIG not in json.dumps(out)
        joined = "\n".join(seen["statements"])
        assert "node_results_json" not in joined
        assert "eval_tasks.prompt" not in joined
        assert "tasks.description" not in joined

    asyncio.run(run())
