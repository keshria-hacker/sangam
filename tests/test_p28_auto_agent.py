"""P28-AUTO-AGENT: automation/agent reliability hunt.

Failing-first findings pinned here:
- The workflow daily cap count and the run creation were not one
  atomic claim (P27 leftover): concurrent runs could both pass the
  count and both spend.
- Sibling entry paths bypassed the cap entirely: App Mode runs and
  bulk runs are new runs, yet neither checked ``max_runs_per_day``;
  a sub-workflow step ran the child with no cap check and no run
  row at all (invisible spend). The manual route also failed open
  on a stored invalid cap (``"5"``, 0, ``true``) where the sync
  path fails closed.
- Secret scrub siblings: ``license_key`` / ``cvv`` / ``card_number``
  names and labelled text forms rode into bundles/history.
- Windows file traps: ``CONIN$``/``CONOUT$``, a space before the
  extension dot, and a name part over 255 *bytes* (multibyte) write
  or crash raw on one OS and mangle on the other.
- Weaker-model drafting: nodes as an id-keyed object and edges as
  ``[from, to]`` pairs were refused outright.
Email still has NO send tool (pinned below); AI drafts are still
never saved or activated.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))



def _ack(definition):
    from backend.effect_kernel import workflow_effect_binding
    from backend.workflows import _expanded
    return workflow_effect_binding(_expanded(definition)).binding_hash

def _run(coro):
    return asyncio.run(coro)


_TEXT_DEF = {"nodes": [{"id": "t", "type": "text",
                        "config": {"template": "hi"}}], "edges": []}


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


async def _seed_user(db, user_id="user-p28"):
    from backend.models import User

    db.add(User(id=user_id, username=user_id.replace("-", "_"),
                password_salt="00", password_hash="x"))
    await db.commit()


def _auth(client, username="p28user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _make_workflow(client, headers, definition, name="Cap"):
    resp = client.post("/api/workflows", headers=headers,
                       json={"name": name, "definition": definition, "enabled": True})
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


def _set_definition(wf_id, definition):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import Workflow

        async with AsyncSessionLocal() as db:
            wf = await db.get(Workflow, wf_id)
            wf.definition_json = json.dumps(definition)
            await db.commit()

    _run(_probe())


# ---------------------------------------------------------------------------
# Daily cap: atomic count+create, every new-run entry path
# ---------------------------------------------------------------------------

def test_daily_cap_concurrent_runs_claim_atomically(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p28atomic.db")
    # Force the race window open: the first run pauses after its row
    # is created but before it commits, so every concurrent attempt
    # counts a day that does not yet include it. A count-then-create
    # cap lets them all through; an atomic claim lets one through.
    from backend import workflows as workflows_mod

    real_record = workflows_mod._record_workflow_event
    delayed = []

    async def slow_record(db, run, event, detail=""):
        if event == "run.started" and not delayed:
            delayed.append(run.id)
            await asyncio.sleep(1.0)
        return await real_record(db, run, event, detail)

    monkeypatch.setattr(workflows_mod, "_record_workflow_event",
                        slow_record)

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import Workflow, WorkflowRun
        from backend.workflows import WorkflowError, run_workflow_row
        from sqlalchemy import select

        definition = dict(_TEXT_DEF, settings={"max_runs_per_day": 1})
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(Workflow(id="wf-atomic", user_id="user-p28",
                            name="Atomic",
                            definition_json=json.dumps(definition),
                            trigger="daily", enabled=True))
            await db.commit()

        async def _attempt():
            async with AsyncSessionLocal() as db:
                wf = await db.get(Workflow, "wf-atomic")
                try:
                    run = await run_workflow_row(wf, db, {})
                except WorkflowError as exc:
                    return ("refused", str(exc))
                return ("ran", run.status)

        outcomes = await asyncio.gather(
            *(_attempt() for _ in range(4)))
        ran = [o for o in outcomes if o[0] == "ran"]
        refused = [o for o in outcomes if o[0] == "refused"]
        assert len(ran) == 1, outcomes
        assert len(refused) == 3, outcomes
        assert all("daily cap" in o[1] for o in refused), outcomes
        async with AsyncSessionLocal() as db:
            runs = (await db.execute(select(WorkflowRun).where(
                WorkflowRun.workflow_id == "wf-atomic"))).scalars().all()
            assert len(runs) == 1

    _run(_probe())


def test_same_idempotency_key_race_returns_winner_not_cap_refusal(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p28idem.db")
    from backend import workflows as workflows_mod

    real_record = workflows_mod._record_workflow_event
    delayed = []

    async def slow_record(db, run, event, detail=""):
        if event == "run.started" and not delayed:
            delayed.append(run.id)
            await asyncio.sleep(1.0)
        return await real_record(db, run, event, detail)

    monkeypatch.setattr(workflows_mod, "_record_workflow_event",
                        slow_record)

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import Workflow, WorkflowRun
        from backend.workflows import run_workflow_row
        from sqlalchemy import select

        definition = dict(_TEXT_DEF, settings={"max_runs_per_day": 1})
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(Workflow(id="wf-idem", user_id="user-p28",
                            name="Idem",
                            definition_json=json.dumps(definition),
                            trigger="daily", enabled=True))
            await db.commit()

        async def _attempt():
            async with AsyncSessionLocal() as db:
                wf = await db.get(Workflow, "wf-idem")
                run = await run_workflow_row(
                    wf, db, {}, idempotency_key="same-key")
                return run.id

        ids = await asyncio.gather(_attempt(), _attempt())
        assert ids[0] == ids[1], ids
        async with AsyncSessionLocal() as db:
            runs = (await db.execute(select(WorkflowRun).where(
                WorkflowRun.workflow_id == "wf-idem"))).scalars().all()
            assert len(runs) == 1

    _run(_probe())


@pytest.mark.parametrize("cap", ["5", 0, -1, True, 10001])
def test_manual_run_invalid_stored_cap_fails_closed(
        tmp_path, monkeypatch, cap):
    client = _db_client(tmp_path, monkeypatch,
                        f"p28manual-{cap}.db".replace("/", "_"))
    headers = _auth(client)
    wf_id = _make_workflow(client, headers, _TEXT_DEF)
    _set_definition(wf_id, dict(_TEXT_DEF,
                                settings={"max_runs_per_day": cap}))
    resp = client.post(f"/api/workflows/{wf_id}/run", headers=headers,
                       json={"input": {}})
    assert resp.status_code == 422, resp.text
    assert "daily cap" in resp.text
    runs = client.get(f"/api/workflows/{wf_id}/runs",
                      headers=headers).json()["runs"]
    assert runs == []


def test_app_run_enforces_daily_cap(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p28app.db")
    headers = _auth(client)
    wf_id = _make_workflow(
        client, headers,
        dict(_TEXT_DEF, settings={"max_runs_per_day": 1}))
    first = client.post(f"/api/workflows/{wf_id}/app/run",
                        headers=headers, json={"inputs": {}})
    assert first.status_code == 202, first.text
    second = client.post(f"/api/workflows/{wf_id}/app/run",
                         headers=headers, json={"inputs": {}})
    assert second.status_code == 429, second.text
    assert "daily cap" in second.text


def test_bulk_run_enforces_daily_cap_honestly(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p28bulk.db")
    headers = _auth(client)
    wf_id = _make_workflow(
        client, headers,
        dict(_TEXT_DEF, settings={"max_runs_per_day": 2}))
    resp = client.post(f"/api/workflows/{wf_id}/bulk-run",
                       headers=headers,
                       json={"inputs": [{}, {}, {}]})
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["count"] == 2, body
    assert body["refused"] == 1, body
    assert "daily cap" in body["refused_reason"]
    runs = client.get(f"/api/workflows/{wf_id}/runs",
                      headers=headers).json()["runs"]
    assert len(runs) == 2


def test_subworkflow_child_cap_and_visible_run_row(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p28sub.db")

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import Workflow, WorkflowRun
        from backend.workflows import run_workflow_row
        from sqlalchemy import select

        child_def = dict(_TEXT_DEF, settings={"max_runs_per_day": 1})
        parent_def = {"nodes": [
            {"id": "a", "type": "workflow",
             "config": {"workflow_id": "wf-child"}},
            {"id": "b", "type": "workflow",
             "config": {"workflow_id": "wf-child"}},
        ], "edges": [{"from": "a", "to": "b"}]}
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(Workflow(id="wf-child", user_id="user-p28",
                            name="Child",
                            definition_json=json.dumps(child_def),
                            trigger="manual", enabled=True))
            parent = Workflow(id="wf-parent", user_id="user-p28",
                              name="Parent",
                              definition_json=json.dumps(parent_def),
                              trigger="manual", enabled=True,
                              effect_ack_hash=_ack(parent_def))
            db.add(parent)
            await db.commit()
            run = await run_workflow_row(parent, db, {})
            assert run.status == "failed", run.status
            assert "daily cap" in (run.error or "")
            child_runs = (await db.execute(select(WorkflowRun).where(
                WorkflowRun.workflow_id == "wf-child"))).scalars().all()
            assert len(child_runs) == 1, (
                "child run must be visible in history and capped")
            assert child_runs[0].status == "succeeded"

    _run(_probe())


# ---------------------------------------------------------------------------
# Secret scrub siblings
# ---------------------------------------------------------------------------

def test_secret_scrub_license_and_payment_names():
    from backend.workflows import scrub_for_export, workflow_bundle

    definition = {"nodes": [{"id": "t", "type": "text", "config": {
        "license_key": "LIC-SECRET-1234",
        "cvv": "987",
        "card_number": "4111111111111111",
        "note": "license_key=LIC-SECRET-1234 cvv=987 "
                "card_number=4111111111111111",
        "sort_key": "name",
        "theme": "dark",
    }}], "edges": []}
    bundle = workflow_bundle("Flow", definition)
    assert "LIC-SECRET-1234" not in json.dumps(bundle)
    assert "4111111111111111" not in json.dumps(bundle)
    assert "987" not in json.dumps(bundle)
    config = bundle["definition"]["nodes"][0]["config"]
    assert config["sort_key"] == "name"
    assert config["theme"] == "dark"
    from backend.agent_runtime.approval import _redact_preview

    preview = _redact_preview(definition["nodes"][0]["config"])
    assert "LIC-SECRET-1234" not in json.dumps(preview)
    assert "4111111111111111" not in json.dumps(preview)
    assert preview["sort_key"] == "name"
    exported = scrub_for_export(definition)
    assert "LIC-SECRET-1234" not in json.dumps(exported)
    assert "4111111111111111" not in json.dumps(exported)


# ---------------------------------------------------------------------------
# Windows file traps
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", [
    "CONIN$.txt", "conout$", "notes/name .txt",
    "é" * 140 + ".txt",
])
def test_windows_file_traps_siblings(tmp_path, monkeypatch, name):
    from backend.config import settings
    from backend.workflows import execute_definition

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    _outputs, results, error = _run(execute_definition(
        {"nodes": [{"id": "w", "type": "file_write",
                    "config": {"path": name, "content": "x"}}],
         "edges": []}, {}))
    assert results["w"]["status"] == "failed", results
    assert error and "Windows" in error


# ---------------------------------------------------------------------------
# Weaker-model drafting repair
# ---------------------------------------------------------------------------

def test_ai_draft_repairs_nodes_object_and_edge_pairs(monkeypatch):
    from backend import llm
    from backend.workflows import ai_assist

    reply = json.dumps({"name": "Hi", "definition": {
        "nodes": {
            "t": {"type": "text", "config": {"template": "hi"}},
            "u": {"type": "text", "config": {"template": "yo"}},
        },
        "edges": [["t", "u"]],
    }})

    async def fake_default(db, user_id=None):
        return "mock::weak"

    async def fake_stream(model, messages, db, temperature=0.7,
                          user_id=None):
        yield reply

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)
    draft = _run(ai_assist("draft", "say hi", db=object(),
                           user_id="u1"))
    assert draft["saved"] is False and draft["activated"] is False
    nodes = draft["definition"]["nodes"]
    assert [n["id"] for n in nodes] == ["t", "u"]
    assert draft["definition"]["edges"] == [{"from": "t", "to": "u"}]


# ---------------------------------------------------------------------------
# Standing rule: email never auto-sends
# ---------------------------------------------------------------------------

def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
