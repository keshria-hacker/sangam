"""Phase 17 P17-PLAN — inline plan annotation.

Plan mode (P8-CODE-1) produced a free-text plan the user could only
read. Now the plan is parsed into steps, the user annotates each step
inline (comment / edit / skip), and approve / approve-with-changes /
reject feeds honestly into execution: the build run receives the
edited steps, the comments as guidance, and the skipped steps as
explicit do-not-do items. Mechanism idea credited in
docs/planning/ADAPTED_CODE_REGISTER.md A128; no branding in the UI.
Counts stay 729/4/0; language held; flagged untouched; local only.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

PLAN_TEXT = """I explored the workspace. The parser lives in one module.

## Plan
1. Add input validation to the parser entry point
2. Write a failing test for empty input
3. Update the README example
4. Run the full test suite

Risks: the README example may drift again.
"""


def test_parse_plan_steps_prefers_plan_section():
    from backend.plan_annotation import parse_plan_steps

    steps = parse_plan_steps(PLAN_TEXT)
    assert [s["text"] for s in steps] == [
        "Add input validation to the parser entry point",
        "Write a failing test for empty input",
        "Update the README example",
        "Run the full test suite",
    ]
    assert [s["id"] for s in steps] == ["step-1", "step-2", "step-3", "step-4"]


def test_parse_plan_steps_bullets_and_no_list():
    from backend.plan_annotation import parse_plan_steps

    steps = parse_plan_steps("Plan:\n- First thing\n* Second thing\n")
    assert [s["text"] for s in steps] == ["First thing", "Second thing"]
    assert parse_plan_steps("Just prose, no steps at all.") == []
    assert parse_plan_steps("") == []


def test_apply_annotations_edit_skip_comment_changes_execution():
    from backend.plan_annotation import apply_annotations, parse_plan_steps

    steps = parse_plan_steps(PLAN_TEXT)
    result = apply_annotations(
        task="Add validation",
        steps=steps,
        decision="approve",
        annotations=[
            {"step_id": "step-1", "text": "Add validation only at the CLI boundary",
             "comment": "Keep the library API unchanged"},
            {"step_id": "step-3", "skipped": True, "comment": "Docs later"},
        ],
    )
    assert result["status"] == "approved_with_changes"
    task = result["execution_task"]
    assert "Add validation only at the CLI boundary" in task
    assert "Keep the library API unchanged" in task
    # Skipped step is a do-not-do, never an approved step.
    approved_part, _, skipped_part = task.partition("Do not do")
    assert "Update the README example" not in approved_part
    assert "Update the README example" in skipped_part
    kept = [s for s in result["steps"] if not s["skipped"]]
    assert [s["id"] for s in kept] == ["step-1", "step-2", "step-4"]
    assert kept[0]["edited"] is True and kept[1]["edited"] is False


def test_apply_annotations_approve_all_and_reject():
    from backend.plan_annotation import apply_annotations, parse_plan_steps

    steps = parse_plan_steps(PLAN_TEXT)
    ok = apply_annotations(task="T", steps=steps, decision="approve",
                           annotations=[])
    assert ok["status"] == "approved"
    assert "1. Add input validation" in ok["execution_task"]

    no = apply_annotations(task="T", steps=steps, decision="reject",
                           annotations=[{"step_id": "step-2",
                                         "comment": "Wrong approach"}])
    assert no["status"] == "rejected"
    assert no["execution_task"] is None


def test_apply_annotations_honest_errors():
    from backend.plan_annotation import apply_annotations, parse_plan_steps

    steps = parse_plan_steps(PLAN_TEXT)
    with pytest.raises(ValueError, match="unknown step"):
        apply_annotations(task="T", steps=steps, decision="approve",
                          annotations=[{"step_id": "step-99"}])
    with pytest.raises(ValueError, match="twice"):
        apply_annotations(task="T", steps=steps, decision="approve",
                          annotations=[{"step_id": "step-1"},
                                       {"step_id": "step-1"}])
    with pytest.raises(ValueError, match="emptied"):
        apply_annotations(task="T", steps=steps, decision="approve",
                          annotations=[{"step_id": "step-1", "text": "  "}])
    with pytest.raises(ValueError, match="Every step"):
        apply_annotations(
            task="T", steps=steps, decision="approve",
            annotations=[{"step_id": s["id"], "skipped": True}
                         for s in steps])
    with pytest.raises(ValueError, match="Choose approve"):
        apply_annotations(task="T", steps=steps, decision="maybe",
                          annotations=[])


def _client(tmp_path, monkeypatch, name="p17plan.db"):
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        # Registration is first-account only; seed later accounts
        # directly (the P15-CAPABILITY precedent), then log in.
        import secrets

        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async def _seed():
            salt = secrets.token_hex(16)
            async with AsyncSessionLocal() as db:
                db.add(User(username=username, password_salt=salt,
                            password_hash=_hash_password(
                                creds["password"], salt)))
                await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _relogin(client, username):
    resp = client.post("/api/auth/login", json={
        "username": username, "password": "StrongPass123!"})
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_plan_run(owner_headers, client, run_id="run-plan-1"):
    """Insert a finished plan-mode run row the way run_history records it."""
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun, User
    from sqlalchemy import select

    async def _seed():
        async with AsyncSessionLocal() as db:
            me = (await db.execute(
                select(User).where(User.username == "p17_owner"))
            ).scalar_one()
            steps = [
                {"kind": "thought", "content": "exploring"},
                {"kind": "plan", "content": "Plan ready",
                 "tool_args": {
                     "task": "Add validation",
                     "run_id": run_id,
                     "steps": [
                         {"id": "step-1", "text": "Add validation"},
                         {"id": "step-2", "text": "Update the README"},
                     ]}},
                {"kind": "done", "content": "plan text"},
            ]
            db.add(AgentRun(id=run_id, user_id=me.id, kind="code-agent",
                            title="Add validation", status="done",
                            steps_json=json.dumps(steps)))
            await db.commit()

    asyncio.run(_seed())


def test_decide_endpoint_owner_scoped_exactly_once(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    owner = _auth(client, "p17_owner")
    other = _auth(client, "p17_other")
    _seed_plan_run(owner, client)

    body = {"run_id": "run-plan-1", "decision": "approve",
            "annotations": [{"step_id": "step-2", "skipped": True}]}
    # Another account cannot decide (or even see) this plan.
    resp = client.post("/api/code-agent/plan/decide", json=body,
                       headers=other)
    assert resp.status_code == 404, resp.text

    owner = _relogin(client, "p17_owner")
    resp = client.post("/api/code-agent/plan/decide", json=body,
                       headers=owner)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "approved_with_changes"
    assert "Add validation" in data["execution_task"]
    approved_part = data["execution_task"].partition("Do not do")[0]
    assert "Update the README" not in approved_part

    # Decisions apply exactly once.
    resp = client.post("/api/code-agent/plan/decide", json=body,
                       headers=owner)
    assert resp.status_code == 409, resp.text


def test_decide_endpoint_reject_and_unknown_run(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    owner = _auth(client, "p17_owner")
    _seed_plan_run(owner, client, run_id="run-plan-2")

    resp = client.post("/api/code-agent/plan/decide",
                       json={"run_id": "nope", "decision": "approve",
                             "annotations": []}, headers=owner)
    assert resp.status_code == 404

    resp = client.post("/api/code-agent/plan/decide",
                       json={"run_id": "run-plan-2", "decision": "reject",
                             "annotations": []}, headers=owner)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "rejected"
    assert resp.json()["execution_task"] is None


def test_plan_mode_emits_structured_plan_step(monkeypatch):
    """The real plan-mode flow yields a `plan` step with parsed steps."""
    import backend.code_agent as ca

    async def fake_run_agent(task, model_id, db, **kwargs):
        assert kwargs["permission_mode"] == "plan"
        assert "## Plan" in kwargs["extra_system"]
        yield ca.AgentStep(kind="thought", content="looking")
        yield ca.AgentStep(kind="answer", content=PLAN_TEXT)

    monkeypatch.setattr(ca, "run_agent", fake_run_agent)

    async def _collect():
        return [s async for s in ca.run_code_agent(
            "Add validation", model_id="mock", db=None,
            permission_mode="plan", run_id="run-x")]

    steps = asyncio.run(_collect())
    plan = [s for s in steps if s.kind == "plan"]
    assert len(plan) == 1
    assert [s["text"] for s in plan[0].tool_args["steps"]][0].startswith(
        "Add input validation")
    assert plan[0].tool_args["run_id"] == "run-x"
    assert steps[-1].kind == "done"


def test_frontend_plan_card_is_keyboard_accessible():
    js = (_ROOT / "mainfiles/frontend/js/features/code-agent/"
          "code-agent.js").read_text(encoding="utf-8")
    assert "Review the plan" in js
    assert "Approve and build" in js
    assert "Approve with changes and build" in js
    assert "Reject plan" in js
    assert "Skip this step" in js
    assert "/code-agent/plan/decide" in js
    # Per-step labelled controls (keyboard + screen-reader reachable).
    assert "Comment on step" in js
    assert "Step ${" in js or "Step ' +" in js or 'Step " +' in js
