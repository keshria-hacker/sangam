"""FIX28-B hunt — backend speed/performance/memory.

6 defect groups fixed:

1. Notebook context assembly fetched every source's full text
   (and ran RAG retrieval for file sources) even for summary
   sources with a stored summary, hauled whole extracted texts /
   chat transcripts for a token-budgeted head, and loaded every
   note whole although later notes are listed omitted. Now
   summary sources skip the fetch, full sources/notes fetch only
   the budget prefix (+ SQL length), entries identical.
2. Media history fetched and JSON-parsed 500 jobs + 500 owned
   rows for any limit/filter. Without a text needle, kind/status
   filter in SQL, only `limit` rows per source are fetched/parsed
   and `count` keeps its capped-at-500-per-source meaning via
   count subqueries. Needle searches keep the old path.
3. Data-analysis run list was unbounded (steps/method/result JSON
   parsed for every run ever). Bounded newest 100, ?limit= to 500,
   like the workflow/media run lists.
4. Hunt-campaign list hydrated full entities, hauling report_json
   (never shown). Light columns.
5. Agent routing (route + dry-run) hydrated every agent whole and
   ran agent_to_dict over it (system_prompt + tool list) to score
   name/description/tags/skills/prompts. Light columns; dry-run
   fetches only the chosen agent's preview fields.
6. Workflow list hydrated full entities, hauling webhook token +
   secret to show a boolean. Light columns + SQL boolean.
"""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

NOW = datetime(2026, 12, 19, tzinfo=UTC)
USER = SimpleNamespace(id="u1")


def _db():
    import backend.hunt_models  # noqa: F401 — register tables
    import backend.models  # noqa: F401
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
    seen["n"] = 0
    seen["statements"].clear()
    return maker, seen


def _reset(seen):
    seen["n"] = 0
    seen["statements"].clear()


# ------------------------------------------------- 1 notebook context
def _seed_notebook(db):
    from backend.models import Chat, Message, Notebook, NotebookNote, NotebookSource, UploadedFile

    db.add(Notebook(id="nb1", user_id="u1", name="N"))
    db.add(UploadedFile(id="fbig", filename="big.txt", owner_id="u1",
                        stored_path="", extension="txt",
                        extracted_text="x" * 100_000))
    db.add(UploadedFile(id="fsmall", filename="s.txt", owner_id="u1",
                        stored_path="", extension="txt",
                        extracted_text="hello world " * 100))
    db.add(Chat(id="chat1", title="C", owner_id="u1"))
    for i in range(30):
        db.add(Message(id=f"m{i}", chat_id="chat1", role="user",
                       content=f"msg{i} " + "y" * 2000,
                       created_at=NOW + timedelta(minutes=i)))
    db.add(NotebookNote(id="note-src", notebook_id="nb1", user_id="u1",
                        title="src note", content="z" * 50_000,
                        created_at=NOW - timedelta(days=2)))
    sources = [
        # summary with stored summary over a huge file
        ("s1", "file", "fbig", "summary", "stored summary"),
        # summary fallback (first 500 chars)
        ("s2", "file", "fsmall", "summary", ""),
        # summary, unavailable file
        ("s3", "file", "missing", "summary", ""),
        # full sources of each kind
        ("s4", "file", "fbig", "full", ""),
        ("s5", "chat", "chat1", "full", ""),
        ("s6", "note", "note-src", "full", ""),
        # full, unavailable (failed URL ingest)
        ("s7", "url", "https://example.invalid", "full", ""),
        # excluded
        ("s8", "file", "fbig", "excluded", ""),
    ]
    for i, (sid, kind, ref, mode, summary) in enumerate(sources):
        db.add(NotebookSource(
            id=sid, notebook_id="nb1", user_id="u1", kind=kind, ref=ref,
            context_mode=mode, summary_text=summary,
            ingest_status="failed" if sid == "s7" else "pending",
            ingest_error="boom" if sid == "s7" else "",
            created_at=NOW + timedelta(minutes=i)))
    for i, size in enumerate([0, 10, 1000, 100_000, 5000]):
        db.add(NotebookNote(id=f"n{i}", notebook_id="nb1", user_id="u1",
                            title=f"note {i}", content="n" * size,
                            created_at=NOW + timedelta(hours=i)))


def _old_context_entries(db, notebook, budget):
    """The pre-FIX28 algorithm, for differential exactness."""
    from backend.api_routes.notebooks_routes import _estimate_tokens, _full_source_text
    from backend.models import NotebookNote, NotebookSource

    async def run():  # noqa: PLR0912 — mirrors the old algorithm branch-for-branch
        used = 0

        def fit(text):
            nonlocal used
            if budget <= 0:
                return None, "omitted: token budget exhausted"
            est = _estimate_tokens(text)
            if used + est <= budget:
                used += est
                return text, None
            remaining = budget - used
            if remaining <= 0:
                return None, "omitted: token budget exhausted"
            notice = f"[truncated to token budget: {budget} tokens]"
            chars = max(0, (remaining - _estimate_tokens(notice)) * 4)
            used = budget
            return text[:chars] + "\n" + notice, notice

        sources = (await db.execute(
            select(NotebookSource).where(
                NotebookSource.user_id == "u1",
                NotebookSource.notebook_id == notebook.id)
            .order_by(NotebookSource.created_at, NotebookSource.id)
        )).scalars().all()
        entries = []
        for source in sources:
            if source.context_mode == "excluded":
                continue
            full_text, unavailable = await _full_source_text(db, source, "")
            if source.context_mode == "summary":
                if source.summary_text:
                    fitted, note = fit(source.summary_text)
                    entry = {"source_id": source.id, "kind": source.kind,
                             "ref": source.ref, "mode": "summary",
                             "origin": "direct"}
                    if fitted is not None:
                        entry["text"] = fitted
                    if note:
                        entry["note"] = note
                    entries.append(entry)
                elif full_text:
                    fitted, note = fit(full_text[:500])
                    entry = {"source_id": source.id, "kind": source.kind,
                             "ref": source.ref, "mode": "summary",
                             "origin": "direct"}
                    if fitted is not None:
                        entry["text"] = fitted
                        entry["note"] = ("extractive fallback: "
                                         "first 500 characters")
                        if note:
                            entry["note"] += f"; {note}"
                    elif note:
                        entry["note"] = note
                    entries.append(entry)
                else:
                    entries.append({"source_id": source.id,
                                    "kind": source.kind, "ref": source.ref,
                                    "mode": "summary", "origin": "direct",
                                    "note": unavailable})
            elif full_text is not None:
                fitted, note = fit(full_text)
                entry = {"source_id": source.id, "kind": source.kind,
                         "ref": source.ref, "mode": "full",
                         "origin": "direct"}
                if fitted is not None:
                    entry["text"] = fitted
                if note:
                    entry["note"] = note
                entries.append(entry)
            else:
                entries.append({"source_id": source.id, "kind": source.kind,
                                "ref": source.ref, "mode": "full",
                                "origin": "direct", "note": unavailable})
        notes = (await db.execute(
            select(NotebookNote).where(
                NotebookNote.user_id == "u1",
                NotebookNote.notebook_id == notebook.id)
            .order_by(NotebookNote.created_at, NotebookNote.id)
        )).scalars().all()
        for note in notes:
            fitted, note_text = fit(note.content or "")
            entry = {"note_id": note.id, "kind": "note", "ref": note.title,
                     "mode": "full", "origin": "direct"}
            if fitted is not None:
                entry["text"] = fitted
            if note_text:
                entry["note"] = note_text
            entries.append(entry)
        return entries

    return run()


def test_notebook_context_exact_at_every_budget():
    from backend.api_routes.notebooks_routes import _context_entries
    from backend.models import Notebook

    maker, _seen = _db()

    async def run():
        async with maker() as db:
            _seed_notebook(db)
            await db.commit()
            notebook = await db.get(Notebook, "nb1")
            for budget in (0, 1, 10, 100, 8000, 100_000):
                expected = await _old_context_entries(db, notebook, budget)
                got = await _context_entries(
                    db, "u1", notebook, q="", budget_tokens=budget)
                assert got == expected, f"budget={budget}"

    asyncio.run(run())


def test_notebook_summary_sources_skip_full_fetch():
    from backend.api_routes.notebooks_routes import _context_entries
    from backend.models import Notebook, NotebookSource, UploadedFile

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(Notebook(id="nb1", user_id="u1", name="N"))
            for i in range(20):
                db.add(UploadedFile(
                    id=f"f{i}", filename=f"f{i}.txt", owner_id="u1",
                    stored_path="", extension="txt",
                    extracted_text="x" * 200_000))
                db.add(NotebookSource(
                    id=f"s{i}", notebook_id="nb1", user_id="u1", kind="file",
                    ref=f"f{i}", context_mode="summary",
                    summary_text=f"summary {i}",
                    created_at=NOW + timedelta(minutes=i)))
            await db.commit()
            notebook = await db.get(Notebook, "nb1")
            _reset(seen)
            entries = await _context_entries(
                db, "u1", notebook, q="query", budget_tokens=8000)
            # sources + one batched summary-head fetch + notes
            # length only: no per-file fetch, no RAG, no N+1
            # (FIX50-D; FIX46's per-source head fetch measured 22).
            assert seen["n"] == 3
            assert [e["text"] for e in entries] == [
                f"summary {i}" for i in range(20)]

    asyncio.run(run())


# ------------------------------------------------- 2 media history
def _seed_media(db):
    from backend.models import ChatGeneratedMediaOwnership, MediaJob

    for i in range(600):
        db.add(MediaJob(
            id=f"mj{i}", user_id="u1",
            kind="image" if i % 3 else "tts",
            status="done" if i % 2 else "failed",
            input_json=json.dumps({"prompt": f"prompt {i}"}),
            result_json=json.dumps({"i": i}),
            created_at=NOW - timedelta(minutes=i)))
    for i in range(600):
        db.add(ChatGeneratedMediaOwnership(
            media_id=f"gm{i}", owner_id="u1",
            claimed_at=NOW - timedelta(minutes=i, seconds=30)))


def test_media_history_fast_path_matches_exact_semantics():
    # RAU-E re-pin (was _matches_old_semantics): Round T-C
    # deliberately replaced the capped-at-500-per-source
    # window with exact SQL counts + limit/offset paging so
    # older items stay findable (see media_history
    # docstring). The old pins (count 1000, succeeded 500,
    # "prompt 599" count 0 past the window) pinned that
    # silent-loss bug, not intended behaviour; offset is
    # now an explicit Query param, passed as FastAPI would.
    # No safety check weakened: owner scoping unchanged.
    from backend.api_routes.conn2_routes import media_history

    maker, _seen = _db()

    async def run():
        async with maker() as db:
            _seed_media(db)
            await db.commit()
            # No filter: exact count 600 + 600, newest merged.
            out = await media_history(limit=20, offset=0,
                                      db=db, user=USER)
            assert out["count"] == 1200
            assert len(out["items"]) == 20
            assert out["items"][0]["id"] == "mj0"
            assert out["items"][1]["id"] == "gm0"
            # kind/status filters apply before the cap, owned rows
            # (image/succeeded) drop out when they cannot match.
            out = await media_history(kind="tts", limit=5,
                                      offset=0, db=db, user=USER)
            assert out["count"] == 200
            assert all(i["kind"] == "tts" for i in out["items"])
            out = await media_history(status="succeeded", limit=5,
                                      offset=0, db=db, user=USER)
            assert out["count"] == 600  # owned only; no job matches
            assert all(i["source"] == "generated" for i in out["items"])
            out = await media_history(kind="image", status="done",
                                      limit=500, offset=0,
                                      db=db, user=USER)
            assert out["count"] == 200
            assert len(out["items"]) == 200
            # Needle searches all rows now: the oldest item
            # is findable instead of past a silent window.
            out = await media_history(q="prompt 599", limit=20,
                                      offset=0, db=db, user=USER)
            assert out["count"] == 1
            assert [i["id"] for i in out["items"]] == ["mj599"]
            out = await media_history(q="prompt 42", limit=20,
                                      offset=0, db=db, user=USER)
            assert [i["id"] for i in out["items"]] == ["mj42", "mj420",
                                                       "mj421", "mj422",
                                                       "mj423", "mj424",
                                                       "mj425", "mj426",
                                                       "mj427", "mj428",
                                                       "mj429"]

    asyncio.run(run())


# ------------------------------------------------- 3 data-analysis runs
def test_data_analysis_run_list_bounded():
    from backend.api_routes.data_analysis_routes import list_runs
    from backend.models import DataAnalysisRun

    maker, _seen = _db()

    async def run():
        async with maker() as db:
            for i in range(150):
                db.add(DataAnalysisRun(
                    id=f"r{i:04d}", user_id="u1", dataset_id="ds1",
                    status="done", result_json=json.dumps({"i": i}),
                    created_at=NOW - timedelta(minutes=i)))
            await db.commit()
            out = await list_runs(db=db, user=USER)
            assert len(out["runs"]) == 100
            assert out["runs"][0]["id"] == "r0000"
            out = await list_runs(limit=500, db=db, user=USER)
            assert len(out["runs"]) == 150
            out = await list_runs(limit=99999, db=db, user=USER)
            assert len(out["runs"]) == 150

    asyncio.run(run())


# ------------------------------------------------- 4 hunt campaigns
def test_hunt_campaign_list_skips_report_json():
    from backend.api_routes.hunt_campaign_routes import list_campaigns
    from backend.hunt_models import HuntCampaign

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(HuntCampaign(
                id="hc1", user_id="u1", name="c1",
                scope_json=json.dumps({"target": "example"}),
                status="active", current_stage="new", run_id="run1",
                report_json="r" * 100_000, created_at=NOW))
            await db.commit()
            _reset(seen)
            out = await list_campaigns(db=db, user=USER)
            # FIX50-D: scope omitted from the list (detail whole).
            assert out == {"campaigns": [{
                "id": "hc1", "name": "c1",
                "status": "active", "current_stage": "new",
                "run_id": "run1"}]}
            assert not any("report_json" in s or "scope_json" in s
                           for s in seen["statements"])

    asyncio.run(run())


# ------------------------------------------------- 5 agent routing
def test_agent_routing_light_columns_same_suggestions():
    from backend.agent_depth import route_agents
    from backend.agent_templates import agent_to_dict
    from backend.api_routes.agents_routes import RouteIn, route_task
    from backend.models import CustomAgent

    maker, seen = _db()

    async def run():
        async with maker() as db:
            agents = []
            for i in range(30):
                agent = CustomAgent(
                    id=f"a{i:04d}", user_id="u1", name=f"agent {i}",
                    description="writes python code" if i % 2 else "draws",
                    system_prompt="p" * 50_000,
                    tool_names=json.dumps(["x"] * 50),
                    skill_names=json.dumps(["python"]),
                    tags=json.dumps(["code"]),
                    suggested_prompts=json.dumps(["write code"]))
                agents.append(agent)
                db.add(agent)
            await db.commit()
            expected = route_agents(
                "write python code", [agent_to_dict(a) for a in agents])
            _reset(seen)
            out = await route_task(
                RouteIn(task="write python code"), db=db, current_user=USER)
            assert out["suggestions"] == expected
            assert not any("system_prompt" in s or "tool_names" in s
                           for s in seen["statements"])

    asyncio.run(run())


# ------------------------------------------------- 6 workflow list
def test_workflow_list_skips_webhook_secrets():
    from backend.api_routes.workflows_routes import list_workflows
    from backend.models import Workflow

    maker, seen = _db()

    async def run():
        async with maker() as db:
            for i, token in enumerate(["tok", "", None]):
                db.add(Workflow(
                    id=f"wf{i}", user_id="u1", name=f"w{i}",
                    definition_json=json.dumps({"nodes": []}),
                    version=2, trigger="manual", webhook_token=token,
                    webhook_secret="s" * 1000, enabled=True,
                    created_at=NOW - timedelta(minutes=i)))
            await db.commit()
            _reset(seen)
            out = await list_workflows(db=db, user=USER)
            assert [w["webhook_token_set"] for w in out["workflows"]] == [
                True, False, False]
            # FIX35-D: definition omitted from the light list
            # (detail route returns it whole).
            assert "definition" not in out["workflows"][0]
            assert not any("webhook_secret" in s
                           for s in seen["statements"])

    asyncio.run(run())
