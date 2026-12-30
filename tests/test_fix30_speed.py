"""FIX30-C hunt — speed/performance/memory (worker C).

8 defect groups fixed:

1. Event-trigger poll hauled + JSON-parsed every event workflow's
   whole definition every 30 s tick, and re-ran the same mailbox
   fingerprint queries per flow. SQL extracts trigger config +
   stored fingerprint; fingerprint once per (kind, owner, path).
2. Recent workflow runs hauled every run's node_results (outputs)
   plus its workflow's whole definition, duplicated per run, to
   count node statuses. SQL extracts node ids + status/prompt.
3. Telling ack-all / escalate scan / mark-spoken hydrated every
   pending telling whole (body included). Light columns, bulk
   conditional updates, full rows for escalation winners only.
4. Calendar reminder tick hauled every candidate's description.
   Light columns.
5. Pixel tiles base64-encoded twice on the event loop (vision
   message + response). Encoded once, off-loop when large, reused;
   caption encode likewise.
6. Agent version list hauled + parsed every snapshot (system
   prompt) for name/policy/skills. SQL multi-path extract.
7. Workbench history list hauled + parsed every run's full
   results (5 MB payload) for an 80-char prompt head. Light list;
   detail route still returns results.
8. Workflow version prune hauled all 50 stored definitions to
   delete the tail. Ids only + bulk delete.
"""
from __future__ import annotations

import asyncio
import json
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
USER = SimpleNamespace(id="u1")


def _db():
    import backend.calendar_models  # noqa: F401 — register tables
    import backend.email_inbox  # noqa: F401
    import backend.ledger_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.night_models  # noqa: F401
    import backend.security_models  # noqa: F401
    import backend.telling_models  # noqa: F401
    import backend.undo_journal_models  # noqa: F401
    import backend.workflow_models  # noqa: F401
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


def _selects(seen, table):
    return [s for s in seen["statements"]
            if s.lstrip().upper().startswith("SELECT") and table in s]


# ------------------------------------------------- 1 event-trigger poll
def test_poll_event_triggers_light_and_fingerprint_once():
    from backend.models import Workflow
    from backend.workflows import poll_event_triggers

    maker, seen = _db()
    big = "x" * 5000

    def definition(state_marker):
        settings = {} if state_marker is None else {
            "_trigger_state": state_marker}
        return json.dumps({
            "nodes": [{"id": "t", "type": "trigger", "config": {}},
                      {"id": "a", "type": "text",
                       "config": {"prompt": big}}],
            "edges": [], "settings": settings})

    async def run():
        async with maker() as db:
            # unchanged (empty mailbox fingerprint), baseline (no
            # state yet), corrupt, nodes-not-a-list
            db.add(Workflow(id="wf-same", user_id="u1", name="Same",
                            trigger="event:email", enabled=True,
                            definition_json=definition("email:|0")))
            db.add(Workflow(id="wf-base", user_id="u1", name="Base",
                            trigger="event:email", enabled=True,
                            definition_json=definition(None)))
            db.add(Workflow(id="wf-corrupt", user_id="u1", name="Bad",
                            trigger="event:email", enabled=True,
                            definition_json="{not json"))
            db.add(Workflow(id="wf-shape", user_id="u1", name="Shape",
                            trigger="event:email", enabled=True,
                            definition_json='{"nodes": {"a": 1}}'))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            fired = await poll_event_triggers(db)
        assert fired == 0
        # one mailbox fingerprint (2 queries) for both email flows
        assert len(_selects(seen, "email_messages")) <= 2
        # the scan extracts in SQL; it never selects the whole
        # definition column as a plain column
        scan = _selects(seen, "workflows")[0]
        assert "json_extract" in scan
        assert "workflows.definition_json AS" not in scan
        async with maker() as db:
            rows = {w.id: w.definition_json for w in (await db.execute(
                select(Workflow))).scalars().all()}
        # baseline recorded, corrupt/shape rows untouched
        assert json.loads(rows["wf-base"])["settings"][
            "_trigger_state"] == "email:|0"
        assert rows["wf-corrupt"] == "{not json"
        assert rows["wf-shape"] == '{"nodes": {"a": 1}}'
        assert json.loads(rows["wf-same"])["settings"][
            "_trigger_state"] == "email:|0"

    asyncio.run(run())


# ------------------------------------------------- 2 recent workflow runs
def test_recent_workflow_runs_summary_light_exact():
    from backend.api_routes.workflows_routes import list_recent_workflow_runs
    from backend.models import Workflow, WorkflowRun

    maker, seen = _db()

    async def run():
        async with maker() as db:
            definition = {"nodes": [
                {"id": "n1", "type": "text",
                 "config": {"prompt": "p" * 5000}},
                {"id": "n2", "type": "text", "config": {}},
                {"id": "n2", "type": "text", "config": {}},
                {"id": "n3", "type": "text", "config": {}},
                {"id": 7, "type": "text", "config": {}},
                "junk",
            ], "edges": []}
            db.add(Workflow(id="wf1", user_id="u1", name="Flow",
                            definition_json=json.dumps(definition)))
            db.add(Workflow(id="wf-bad", user_id="u1", name="Bad",
                            definition_json="{corrupt"))
            db.add(WorkflowRun(
                id="r1", workflow_id="wf1", user_id="u1",
                status="awaiting_input", started_at=NOW,
                node_results_json=json.dumps({
                    "n1": {"status": "succeeded",
                           "output": "o" * 5000},
                    "n2": {"status": "failed_continued",
                           "output": "o" * 5000},
                    "n3": {"status": "awaiting_input",
                           "prompt": "Which one?"},
                })))
            db.add(WorkflowRun(
                id="r2", workflow_id="wf-bad", user_id="u1",
                status="failed", started_at=NOW - timedelta(minutes=1),
                node_results_json="{corrupt"))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_recent_workflow_runs(
                db=db, user=USER, limit=20)
        assert [r["id"] for r in out["runs"]] == ["r1", "r2"]
        # duplicate n2 counts twice; non-string id + junk excluded
        assert out["runs"][0]["summary"] == {
            "total": 4, "completed": 1, "failed": 2, "skipped": 0,
            "awaiting_input": 1, "pending": 0,
            "blocked": {"node_id": "n3", "prompt": "Which one?"}}
        # corrupt definition/results degrade, never crash Activity
        assert out["runs"][1]["summary"] == {
            "total": 0, "completed": 0, "failed": 0, "skipped": 0,
            "awaiting_input": 0, "pending": 0, "blocked": None}
        assert "oooo" not in json.dumps(out)

    asyncio.run(run())


# ------------------------------------------------- 3 telling light
def test_telling_ack_escalate_spoken_light_exact():
    from backend.telling import acknowledge_all, escalate_due, mark_spoken
    from backend.telling_models import TellingEvent

    maker, seen = _db()
    naive = NOW.replace(tzinfo=None)

    def telling(tid, **kw):
        base = {"id": tid, "user_id": "u1", "source": "job",
                "importance": "needs-you", "title": "T",
                "body": "b" * 5000, "dedupe_key": f"k-{tid}",
                "status": "pending", "created_at": naive,
                "deliver_after": naive}
        base.update(kw)
        return TellingEvent(**base)

    async def run():
        async with maker() as db:
            db.add(telling("t-due", created_at=naive - timedelta(hours=5),
                           deliver_after=naive - timedelta(hours=5)))
            db.add(telling("t-fresh"))
            db.add(telling("t-info", importance="info"))
            await db.commit()
        prefs = {"enabled": True, "quiet_start": "", "quiet_end": "",
                 "timezone": "UTC", "speak_urgent": False,
                 "sources": {"job": True}}
        _reset(seen)
        async with maker() as db:
            won = await escalate_due(db, user_id="u1", prefs=prefs,
                                     now=NOW)
            await db.commit()
        assert [e.id for e in won] == ["t-due"]
        assert won[0].body == "b" * 5000  # winner row is whole
        assert won[0].repeat_count == 2
        assert won[0].spoken is False
        # the scan itself never selected title/body
        scan = _selects(seen, "telling_events")[0]
        assert "body" not in scan and "title" not in scan

        _reset(seen)
        async with maker() as db:
            assert await mark_spoken(
                db, user_id="u1",
                event_ids=["t-due", "t-due", "t-fresh", "missing"]) == 2
            await db.commit()
            assert await mark_spoken(
                db, user_id="u1", event_ids=["t-due"]) == 0
        for stmt in _selects(seen, "telling_events"):
            assert "body" not in stmt

        _reset(seen)
        async with maker() as db:
            # quiet hours off in stored prefs by default here:
            # acknowledge_all loads its own prefs (enabled default)
            count = await acknowledge_all(db, user_id="u1", now=NOW)
            await db.commit()
        assert count == 3
        scan = _selects(seen, "telling_events")[0]
        assert "body" not in scan and "title" not in scan
        async with maker() as db:
            statuses = dict((await db.execute(select(
                TellingEvent.id, TellingEvent.status))).all())
        assert set(statuses.values()) == {"acknowledged"}

    asyncio.run(run())


# ------------------------------------------------- 4 calendar reminders
def test_fire_due_reminders_light_columns():
    from backend.calendar_events import fire_due_reminders
    from backend.calendar_models import CalendarEvent
    from backend.models import Notification

    maker, seen = _db()
    naive = NOW.replace(tzinfo=None)

    async def run():
        async with maker() as db:
            db.add(CalendarEvent(
                id="e-due", user_id="u1", title="Dentist",
                description="d" * 20000, location="Clinic",
                starts_at=naive + timedelta(minutes=30),
                ends_at=naive + timedelta(hours=1),
                timezone="UTC", reminder_minutes_json="[60]"))
            db.add(CalendarEvent(
                id="e-far", user_id="u1", title="Trip",
                description="d" * 20000, location="",
                starts_at=naive + timedelta(days=2),
                ends_at=naive + timedelta(days=2, hours=1),
                timezone="UTC", reminder_minutes_json="[60]"))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await fire_due_reminders(db, user_id="u1", now=NOW)
            await db.commit()
        assert out == {"fired": 1, "checked_events": 2}
        scan = _selects(seen, "calendar_events")[0]
        assert "description" not in scan
        async with maker() as db:
            notes = (await db.execute(select(Notification))).scalars().all()
        assert len(notes) == 1
        assert "Dentist starts in 60 minutes" in notes[0].title
        assert "Clinic" in notes[0].body

    asyncio.run(run())


# ------------------------------------------------- 5 pixel encode once
def test_pixel_tiles_encoded_once_off_loop(monkeypatch):
    from backend import pixel_rag

    main_thread = threading.get_ident()
    calls = []
    real = pixel_rag._encode_tiles

    def spy(tiles):
        calls.append(threading.get_ident())
        return real(tiles)

    monkeypatch.setattr(pixel_rag, "_encode_tiles", spy)
    tiles = [{"index": i, "y_offset": i, "width": 10, "height": 10,
              "sha256": "s",
              "png_bytes": b"\x89PNG\r\n\x1a\n" + b"z" * 200_000}
             for i in range(2)]

    async def render(_url):
        return {"tiles": tiles, "truncated": False,
                "page_width": 10, "page_height": 20}

    async def vision(messages):
        return "read it"

    out = asyncio.run(pixel_rag.pixel_read_page(
        "https://example.com", "what?", vision_fn=vision,
        model_id="m", render_fn=render))
    assert out["status"] == "ok"
    assert out["vision_text"] == "read it"
    assert len(calls) == 1  # one encode for vision + response
    assert calls[0] != main_thread  # large set hops threads
    assert out["tiles"][0]["image_b64"] == real(tiles)[0]


# ------------------------------------------------- 6 agent versions
def test_agent_versions_light_extract_exact():
    from backend.api_routes.agents_routes import list_agent_versions
    from backend.models import CustomAgent, CustomAgentVersion

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(CustomAgent(id="a1", user_id="u1", name="A",
                               system_prompt="p" * 5000,
                               config_version=3))
            snaps = [
                (3, json.dumps({"name": "A",
                                "approval_policy": "default",
                                "skill_names": ["s1"],
                                "system_prompt": "p" * 5000})),
                (2, json.dumps({"name": "Old"})),  # skills missing
                (1, json.dumps({"name": "Older",
                                "approval_policy": True,
                                "skill_names": None})),
                (0, "{corrupt"),
            ]
            for i, (version, snap) in enumerate(snaps):
                db.add(CustomAgentVersion(
                    id=f"v{i}", agent_id="a1", user_id="u1",
                    version=version, snapshot_json=snap,
                    created_at=NOW))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_agent_versions(
                "a1", limit=100, db=db, current_user=USER)
        assert out["current_version"] == 3
        by_version = {v["version"]: v for v in out["versions"]}
        assert by_version[3]["name"] == "A"
        assert by_version[3]["skill_names"] == ["s1"]
        assert by_version[3]["current"] is True
        assert by_version[2]["skill_names"] == []  # missing -> []
        assert by_version[2]["approval_policy"] is None
        assert by_version[1]["skill_names"] is None  # explicit null
        assert by_version[1]["approval_policy"] is True
        assert by_version[0]["name"] is None  # corrupt degrades
        assert by_version[0]["skill_names"] == []
        assert "pppp" not in json.dumps(out)
        # agent lookup is config_version only, never the prompt
        agent_selects = _selects(seen, "custom_agents")
        assert agent_selects
        assert all("system_prompt" not in s for s in agent_selects)

    asyncio.run(run())


# ------------------------------------------------- 7 workbench list
def test_workbench_list_light_detail_whole():
    from backend.api_routes.prompt_ide_routes import get_workbench_run, list_workbench_runs
    from backend.models import WorkbenchRun

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(WorkbenchRun(
                id="wb1", user_id="u1", prompt_text="p" * 500,
                models_json='["m1", "m2"]',
                results_json=json.dumps(
                    [{"model": "m1", "output": "o" * 5000}]),
                created_at=NOW))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_workbench_runs(db=db, current_user=USER)
            detail = await get_workbench_run(
                "wb1", db=db, current_user=USER)
        run_row = out["runs"][0]
        assert "results" not in run_row
        assert run_row["prompt"] == "p" * 81  # head + ellipsis proof
        assert run_row["models"] == ["m1", "m2"]
        assert "oooo" not in json.dumps(out)
        # detail still returns the whole record
        assert detail["results"][0]["output"] == "o" * 5000
        assert detail["prompt"] == "p" * 500
        scan = _selects(seen, "workbench_runs")[0]
        assert "results_json" not in scan

    asyncio.run(run())


# ------------------------------------------------- 8 snapshot prune
def test_workflow_snapshot_prune_ids_only():
    from backend.api_routes.workflows_routes import _snapshot_version
    from backend.models import Workflow
    from backend.workflow_models import WorkflowVersion

    maker, seen = _db()

    async def run():
        async with maker() as db:
            wf = Workflow(id="wf1", user_id="u1", name="W", version=99,
                          definition_json=json.dumps(
                              {"nodes": [], "pad": "x" * 5000}))
            db.add(wf)
            for i in range(55):
                db.add(WorkflowVersion(
                    id=f"wv{i:03d}", workflow_id="wf1", user_id="u1",
                    version=i + 1, name="W",
                    definition_json=json.dumps(
                        {"nodes": [], "pad": "x" * 5000}),
                    created_at=(NOW - timedelta(days=1, minutes=55 - i)
                                ).replace(tzinfo=None)))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            wf = await db.get(Workflow, "wf1")
            await _snapshot_version(db, wf)
            await db.commit()
        # prune select carries ids only, never definitions
        prune = [s for s in _selects(seen, "workflow_versions")
                 if "OFFSET" in s.upper()]
        assert prune and all("definition_json" not in s for s in prune)
        async with maker() as db:
            count = await db.scalar(select(func.count()).select_from(
                WorkflowVersion))
            versions = sorted((await db.execute(select(
                WorkflowVersion.version))).scalars().all())
        assert count == 49  # same cap semantics as rows[49:]
        assert versions[-1] == 99  # the new snapshot is kept
        assert 1 not in versions  # oldest pruned

    asyncio.run(run())
