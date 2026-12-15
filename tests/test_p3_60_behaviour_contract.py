"""Phase 3 P3-60 tests: behaviour contract for the agent loop (#66 karpathy-skills).

Covers the adapted four principles in the code-agent prompt (and
their absence from the chat prompt), the completion-contract parse
(full / lite / incomplete / untraced touched file), the trivial-task
lite path, the deterministic surgical flag (fires on an untraced
line, silent on a traced one, never on blank/comment lines), the
recorded ``behaviour_contract`` step on a real loop run, the
surgical ``review`` step on review runs, run-record persistence of
the contract step, and the registry skill.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

FULL_ANSWER = """Done. Added the timeout validation to save_user.

Assumptions:
- save_user is the only writer of the users table
- the timeout is in seconds
Success criteria:
- [Validate timeout] → verify: invalid timeouts are rejected with 400
- [Keep existing callers working] → verify: existing tests pass
Changed lines:
- backend/users.py:42 — validates the timeout before writing
"""

DIFF = """diff --git a/backend/users.py b/backend/users.py
--- a/backend/users.py
+++ b/backend/users.py
@@ -40,6 +40,8 @@ def save_user(user):
     if user is None:
         raise ValueError("user is required")
+    if timeout < 0 or timeout > 3600:
+        raise ValueError("timeout out of range")
+    print("DEBUG hello world")
     db.insert(user)
     return user
"""


# --------------------------------------------------------------------------
# Prompt: the four principles (D-P60-1)
# --------------------------------------------------------------------------


def test_code_agent_prompt_carries_the_four_principles():
    from backend.code_agent import CHAT_AGENT_SYSTEM, CODE_AGENT_SYSTEM

    lowered = CODE_AGENT_SYSTEM.lower()
    assert "think before coding" in lowered
    assert "assumptions" in lowered
    assert "simplest change that works" in lowered
    assert "surgical changes only" in lowered
    assert "goals you can verify" in lowered
    assert "[step] → verify: [check]" in CODE_AGENT_SYSTEM
    assert "karpathy" not in lowered
    # Chat turns keep the plain prompt — no contract, no contract step.
    assert "Behaviour contract" not in CHAT_AGENT_SYSTEM


# --------------------------------------------------------------------------
# Trivial-task lite path (D-P60-4)
# --------------------------------------------------------------------------


def test_is_trivial_task_scales_down_only_small_tasks():
    from backend.agent_runtime.behaviour_contract import is_trivial_task

    assert is_trivial_task("Fix the typo in the README")
    assert is_trivial_task("Fix a spelling mistake")
    assert is_trivial_task("What does save_user do?")
    assert is_trivial_task("Rename foo to bar")
    assert not is_trivial_task("Add timeout validation to save_user and write tests for it")
    assert not is_trivial_task("How do I add a new provider?")
    assert not is_trivial_task("")
    assert not is_trivial_task(
        "Fix the typo in the README and also refactor the whole users module now"
    )


# --------------------------------------------------------------------------
# Completion-contract parsing (D-P60-2)
# --------------------------------------------------------------------------


def test_parse_full_contract_is_complete():
    from backend.agent_runtime.behaviour_contract import parse_run_contract

    contract = parse_run_contract(
        FULL_ANSWER, "Add timeout validation to save_user", touched_files=["backend/users.py"]
    )
    assert contract["assumptions"] == [
        "save_user is the only writer of the users table",
        "the timeout is in seconds",
    ]
    assert contract["criteria"] == [
        {"step": "[Validate timeout]", "verify": "invalid timeouts are rejected with 400"},
        {"step": "[Keep existing callers working]", "verify": "existing tests pass"},
    ]
    assert contract["changed_lines"] == [
        {"file": "backend/users.py", "line": 42, "reason": "validates the timeout before writing"}
    ]
    assert contract["lite"] is False
    assert contract["contract_complete"] is True


def test_parse_missing_sections_is_honestly_incomplete():
    from backend.agent_runtime.behaviour_contract import parse_run_contract

    contract = parse_run_contract("Done, I think.", "Add timeout validation to save_user")
    assert contract["assumptions"] == []
    assert contract["criteria"] == []
    assert contract["changed_lines"] == []
    assert contract["contract_complete"] is False


def test_parse_untraced_touched_file_is_incomplete():
    from backend.agent_runtime.behaviour_contract import parse_run_contract

    contract = parse_run_contract(
        FULL_ANSWER,
        "Add timeout validation to save_user",
        touched_files=["backend/users.py", "backend/other.py"],
    )
    assert contract["contract_complete"] is False


def test_parse_lite_task_needs_only_one_verified_criterion():
    from backend.agent_runtime.behaviour_contract import parse_run_contract

    answer = "Fixed.\n\nSuccess criteria:\n- [Typo fixed] → verify: the word reads correctly\n"
    contract = parse_run_contract(answer, "Fix the typo in the README")
    assert contract["lite"] is True
    assert contract["contract_complete"] is True
    lite_bare = parse_run_contract("Fixed.", "Fix the typo in the README")
    assert lite_bare["lite"] is True
    assert lite_bare["contract_complete"] is False


def test_format_contract_step_names_what_is_missing():
    from backend.agent_runtime.behaviour_contract import (
        format_contract_step,
        parse_run_contract,
    )

    text = format_contract_step(parse_run_contract("Done.", "Add timeout validation to save_user"))
    assert "Behaviour contract (full)" in text
    assert "Contract incomplete" in text
    assert "assumptions" in text


# --------------------------------------------------------------------------
# Surgical flag (D-P60-3)
# --------------------------------------------------------------------------


def test_surgical_flag_fires_on_untraced_line_only():
    from backend.agent_runtime.behaviour_contract import flag_untraced_lines

    result = flag_untraced_lines("Add timeout validation to save_user", DIFF)
    assert result["checked"] == 3
    assert len(result["flags"]) == 1
    flag = result["flags"][0]
    assert flag["file"] == "backend/users.py"
    assert flag["line"] == 44
    assert "DEBUG hello world" in flag["text"]


def test_surgical_flag_silent_when_everything_traces():
    from backend.agent_runtime.behaviour_contract import (
        flag_untraced_lines,
        format_surgical_review,
    )

    traced = DIFF.replace('+    print("DEBUG hello world")\n', "")
    result = flag_untraced_lines("Add timeout validation to save_user", traced)
    assert result["flags"] == []
    assert "all 2 added line(s) trace" in format_surgical_review(result)


def test_surgical_flag_never_flags_blank_or_comment_lines():
    from backend.agent_runtime.behaviour_contract import flag_untraced_lines

    diff = (
        "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n"
        "@@ -1,1 +1,4 @@\n x = 1\n+\n+# a drive-by comment\n+    y = 2\n"
    )
    result = flag_untraced_lines("Add timeout validation", diff)
    assert result["checked"] == 1
    assert len(result["flags"]) == 1
    assert result["flags"][0]["text"] == "y = 2"


# --------------------------------------------------------------------------
# The loop records the contract step
# --------------------------------------------------------------------------


def _llm_resp(text="", tool_calls=None):
    message = SimpleNamespace(
        content=text,
        tool_calls=[
            SimpleNamespace(
                id=call.get("id", f"call-{i + 1}"),
                type="function",
                function=SimpleNamespace(
                    name=call["name"], arguments=json.dumps(call.get("arguments", {}))
                ),
            )
            for i, call in enumerate(tool_calls or [])
        ],
    )
    return SimpleNamespace(
        id="resp-1",
        model="mock::smoke-test",
        choices=[
            SimpleNamespace(
                message=message, finish_reason="tool_calls" if tool_calls else "stop", index=0
            )
        ],
        usage=None,
    )


class _ScriptedAdapter:
    """One scripted reply; the loop's provider seam."""

    def __init__(self, text):
        self.text = text
        self.seen_system = ""

    async def complete_with_tools(self, model_id, messages, tools):  # noqa: ARG002 — fake keeps the adapter signature; it answers from a script
        for message in messages or []:
            if message.get("role") == "system":
                self.seen_system = str(message.get("content") or "")
        return _llm_resp(text=self.text)


@pytest.mark.asyncio
async def test_run_agent_records_complete_contract_step():
    from backend import code_agent

    adapter = _ScriptedAdapter(FULL_ANSWER)
    steps = []
    async for step in code_agent.run_agent(
        "Add timeout validation to save_user",
        "mock::smoke-test",
        db=None,
        system_prompt=code_agent.CODE_AGENT_SYSTEM,
        max_tools_per_turn=0,
        provider_adapter=adapter,
    ):
        steps.append(step)
    assert "Behaviour contract" in adapter.seen_system
    contract_steps = [s for s in steps if s.kind == "behaviour_contract"]
    assert len(contract_steps) == 1
    args = contract_steps[0].tool_args
    assert args["contract_complete"] is True
    assert args["lite"] is False
    assert len(args["assumptions"]) == 2
    assert args["criteria"][0]["verify"] == ("invalid timeouts are rejected with 400")
    assert args["changed_lines"][0]["file"] == "backend/users.py"
    assert any(s.kind == "answer" for s in steps)


@pytest.mark.asyncio
async def test_run_agent_without_contract_prompt_records_no_step():
    from backend import code_agent

    adapter = _ScriptedAdapter("Done.")
    steps = []
    async for step in code_agent.run_agent(
        "hello",
        "mock::smoke-test",
        db=None,
        system_prompt=code_agent.CHAT_AGENT_SYSTEM,
        max_tools_per_turn=0,
        provider_adapter=adapter,
    ):
        steps.append(step)
    assert not any(s.kind == "behaviour_contract" for s in steps)
    assert any(s.kind == "answer" for s in steps)


def test_behaviour_contract_step_is_recorded_on_runs():
    from backend.run_history import _RECORDED_STEP_KINDS, append_step

    assert "behaviour_contract" in _RECORDED_STEP_KINDS
    steps: list[dict] = []
    append_step(
        steps,
        {
            "kind": "behaviour_contract",
            "content": "Behaviour contract (full): 2 assumption(s)",
            "tool_args": {"contract_complete": True, "lite": False},
        },
    )
    assert len(steps) == 1
    assert steps[0]["kind"] == "behaviour_contract"
    assert steps[0]["tool_args"]["contract_complete"] is True


# --------------------------------------------------------------------------
# Review runs carry the surgical step (D-P60-3)
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_review_agent_flags_untraced_lines_with_diff(monkeypatch):
    import backend.code_agent as ca
    from backend.code_agent import AgentStep

    async def fake_run_agent(*args, **kwargs):  # noqa: ARG002
        assert "Surgical-changes rule" in kwargs.get("extra_system", "")
        yield AgentStep(kind="answer", content="Looks fine overall.")

    monkeypatch.setattr(ca, "run_agent", fake_run_agent)
    steps = [
        s
        async for s in ca.run_review_agent(
            "Review the change to save_user with timeout validation",
            "mock::smoke-test",
            db=None,
            diff_text=DIFF,
        )
    ]
    assert steps[0].kind == "done"
    review = steps[-1]
    assert review.kind == "review"
    assert review.tool_args["reviewer"] == "surgical"
    assert review.tool_args["checked_lines"] == 3
    assert len(review.tool_args["flags"]) == 1
    assert "nothing was reverted" in review.content


@pytest.mark.asyncio
async def test_review_agent_without_diff_has_no_surgical_step(monkeypatch):
    import backend.code_agent as ca
    from backend.code_agent import AgentStep

    async def fake_run_agent(*args, **kwargs):  # noqa: ARG002
        yield AgentStep(kind="answer", content="Looks fine overall.")

    monkeypatch.setattr(ca, "run_agent", fake_run_agent)
    steps = [s async for s in ca.run_review_agent("Review the change", "mock::smoke-test", db=None)]
    assert steps[-1].kind == "done"
    assert not any(s.kind == "review" for s in steps)


# --------------------------------------------------------------------------
# Route: real backend, mock provider, run record carries the step
# --------------------------------------------------------------------------


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p60.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "p60_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _run_id_for(client, headers, title):
    runs = client.get("/api/runs", headers=headers).json()["runs"]
    found = [run for run in runs if run.get("title") == title]
    assert len(found) == 1, runs
    return found[0]["id"]


def test_route_code_agent_run_records_contract_step(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    task = "Add timeout validation to save_user"
    r = client.post(
        "/api/code-agent/run", json={"task": task, "model": "mock::smoke-test"}, headers=headers
    )
    assert r.status_code == 200, r.text
    events = [
        json.loads(part[5:].strip())
        for part in r.text.split("\n\n")
        if part.strip().startswith("data:")
    ]
    contract = [e for e in events if e["kind"] == "behaviour_contract"]
    assert len(contract) == 1
    # The mock echoes the task without close-out sections, so the
    # recorded contract is honestly incomplete — never invented.
    assert contract[0]["tool_args"]["contract_complete"] is False
    assert contract[0]["tool_args"]["assumptions"] == []
    run = client.get(f"/api/runs/{_run_id_for(client, headers, task)}", headers=headers).json()
    recorded = [s for s in run["steps"] if s["kind"] == "behaviour_contract"]
    assert len(recorded) == 1
    assert recorded[0]["tool_args"]["lite"] is False


def test_route_review_run_with_diff_records_surgical_step(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    task = "Review the change to save_user with timeout validation"
    r = client.post(
        "/api/code-agent/run",
        json={"task": task, "model": "mock::smoke-test", "mode": "review", "diff": DIFF},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    events = [
        json.loads(part[5:].strip())
        for part in r.text.split("\n\n")
        if part.strip().startswith("data:")
    ]
    review = [
        e
        for e in events
        if e["kind"] == "review" and e.get("tool_args", {}).get("reviewer") == "surgical"
    ]
    assert len(review) == 1
    assert len(review[0]["tool_args"]["flags"]) == 1
    run = client.get(
        f"/api/runs/{_run_id_for(client, headers, 'Review: ' + task)}", headers=headers
    ).json()
    recorded = [
        s
        for s in run["steps"]
        if s["kind"] == "review" and s.get("tool_args", {}).get("reviewer") == "surgical"
    ]
    assert len(recorded) == 1


# --------------------------------------------------------------------------
# Registry skill
# --------------------------------------------------------------------------


def test_behaviour_contract_skill_in_registry_and_index():
    import json

    from backend.skills.discovery import discover_skills

    report = discover_skills(_ROOT)
    found = [s for s in report["skills"] if s["id"] == "behaviour-contract"]
    assert len(found) == 1
    assert found[0]["pack"] == "engineering"
    index = json.loads((_ROOT / "mainfiles" / "backend" / "skills" / "index.json").read_text(encoding="utf-8"))
    assert any(s["id"] == "behaviour-contract" for s in index["skills"])
    from backend.code_agent import match_skills
    from backend.skills.registry import _parse_skill_file

    skill = _parse_skill_file(
        _ROOT
        / "mainfiles"
        / "backend"
        / "skills"
        / "packs"
        / "engineering"
        / "skills"
        / "behaviour-contract"
        / "SKILL.md"
    )
    assert skill is not None and skill.id == "behaviour-contract"
    fired = match_skills("/behaviour-contract review the surgical change", [skill])
    assert any(getattr(s, "id", "") == "behaviour-contract" for s in fired)


def test_behaviour_contract_skill_passes_skill_checks():
    from backend.skills.verify import run_skill_checks

    skill_dir = (
        _ROOT
        / "mainfiles"
        / "backend"
        / "skills"
        / "packs"
        / "engineering"
        / "skills"
        / "behaviour-contract"
    )
    report = run_skill_checks(skill_dir)
    assert report["failed"] == 0, report["checks"]
