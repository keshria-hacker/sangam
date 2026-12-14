"""Phase 3 batch P3-37 — ECC enforced-loop mechanisms.

Non-vacuity throughout:
* a reviewer that sees a planted defect must flag it — a fake
  reviewer runner returning a blocking verdict on a defect-bearing
  diff yields a ``block`` verdict AND a ``kind="review"`` step, and
  the lifecycle run ends with an error step and never finishes;
  a clean diff must pass (all seven stages complete);
* a reply with no verdict marker parses as ``unknown`` and never
  blocks — the gate is the reviewer's stated verdict, not a guess;
* a planted secret in the pre-flight scan must block the run before
  any model call (the provider adapter is never invoked), and the
  secret value never appears in the scan report;
* a disabled remember step stores nothing — the code-agent run with
  ``remember`` off (the default) leaves the learnings store empty,
  while the same run with ``remember`` on stores the quoted lesson;
* the progressive-disclosure measurement is computed from the real
  injection output on the real registry — a saving of zero would
  fail the test, so the measurement cannot pass on a vacuous input.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

USER = "p337_user"
# A planted secret for the pre-flight tests. It matches the defense
# patterns (api_key assignment + OpenAI key shape) and must NEVER
# appear in a scan report.
PLANTED_SECRET = 'api_key = "sk-proj-abcdefghij1234567890abcd"'
PLANTED_SECRET_VALUE = "sk-proj-abcdefghij1234567890abcd"


# ---------------------------------------------------------------------------
# 1. Verdict parsing (pure)
# ---------------------------------------------------------------------------

def test_parse_review_verdict_block_with_findings():
    from backend.enforced_loop import parse_review_verdict
    text = (
        "I read greet.py. The change deletes the input check.\n"
        "critical: removed validation lets an empty name crash the caller.\n"
        "major: no test covers the new path.\n"
        "verdict: block"
    )
    parsed = parse_review_verdict(text)
    assert parsed["verdict"] == "block"
    assert parsed["findings"][0]["severity"] == "critical"
    assert "empty name" in parsed["findings"][0]["text"]
    assert {f["severity"] for f in parsed["findings"]} == {"critical", "major"}


def test_parse_review_verdict_approve_and_approve_with_fixes():
    from backend.enforced_loop import parse_review_verdict
    assert parse_review_verdict("Looks good.\nverdict: approve")["verdict"] == "approve"
    assert parse_review_verdict(
        "minor: rename this.\nverdict: approve with fixes")["verdict"] == "approve_with_fixes"


def test_parse_review_verdict_unknown_never_guessed():
    from backend.enforced_loop import fresh_review_blocks, parse_review_verdict
    # Findings without a verdict marker are recorded, not invented
    # into a gate outcome — and unknown never blocks.
    parsed = parse_review_verdict(
        "Mock agent reply. You said: review this.\n"
        "critical: something looks off here.")
    assert parsed["verdict"] == "unknown"
    assert len(parsed["findings"]) == 1
    assert fresh_review_blocks(parsed["verdict"]) is False
    assert fresh_review_blocks("block") is True
    assert fresh_review_blocks("approve") is False


def test_build_review_task_carries_only_task_files_and_output():
    from backend.enforced_loop import build_review_task
    task = build_review_task(
        "Add a farewell helper", ["greet.py"], "Stage output: implemented it")
    assert "Add a farewell helper" in task
    assert "greet.py" in task
    assert "implemented it" in task
    assert "verdict: block" in task  # the reviewer is told how to verdict


# ---------------------------------------------------------------------------
# 1b. Fresh-context review runner (fake reviewer)
# ---------------------------------------------------------------------------

def _fake_reviewer(reply, seen=None):
    async def _run(task, model_id, db, **kwargs):
        if seen is not None:
            seen.append(task)
        yield SimpleNamespace(kind="done", content=reply, tool_name="",
                              tool_args={}, approval_id="", stage="",
                              stage_status="")
    return _run


@pytest.mark.asyncio
async def test_fresh_context_review_flags_planted_defect():
    from backend.enforced_loop import (
        build_review_task,
        run_fresh_context_review,
    )
    seen: list[str] = []
    defect_reply = (
        "I read greet.py. The diff deletes the None guard.\n"
        "critical: greet(None) now raises instead of returning a fallback.\n"
        "verdict: block")
    result = await run_fresh_context_review(
        "Add a farewell helper", ["greet.py"], "removed the None guard",
        model_id="mock::smoke-test", db=None, user_id=USER,
        review_runner=_fake_reviewer(defect_reply, seen))
    assert result["verdict"] == "block"
    assert result["fresh_context"] is True
    assert result["files_reviewed"] == ["greet.py"]
    assert any("None" in f["text"] for f in result["findings"])
    # The reviewer received ONLY the built task — no build
    # conversation turns travel with it.
    assert seen == [build_review_task(
        "Add a farewell helper", ["greet.py"], "removed the None guard")]


@pytest.mark.asyncio
async def test_fresh_context_review_clean_diff_passes_and_unknown_records():
    from backend.enforced_loop import run_fresh_context_review
    clean = await run_fresh_context_review(
        "Add a farewell helper", ["greet.py"], "added farewell()",
        model_id="mock::smoke-test", db=None, user_id=USER,
        review_runner=_fake_reviewer("Looks fine.\nverdict: approve"))
    assert clean["verdict"] == "approve"
    unknown = await run_fresh_context_review(
        "Add a farewell helper", ["greet.py"], "added farewell()",
        model_id="mock::smoke-test", db=None, user_id=USER,
        review_runner=_fake_reviewer("Mock agent reply. You said: review this."))
    assert unknown["verdict"] == "unknown"


# ---------------------------------------------------------------------------
# 1c. Lifecycle wiring (fake loop turns + fake reviewer)
# ---------------------------------------------------------------------------

class _FakeStageLoop:
    """One canned answer per stage; the build turn writes a file."""

    def __init__(self):
        self.calls: list[dict] = []

    async def __call__(self, task, model_id, db, **kwargs):  # noqa: ARG002 — fake must keep the real run_agent signature
        from backend.code_agent import AgentStep

        self.calls.append({"task": task})
        if "Stage: Build" in task:
            yield AgentStep(
                kind="tool_call",
                content='write_file({"path": "greet.py"})',
                tool_name="write_file", tool_args={"path": "greet.py"})
            yield AgentStep(kind="answer",
                            content="Stage output: implemented greet.py")
        else:
            yield AgentStep(kind="answer", content="Stage output: ok")


@pytest.mark.asyncio
async def test_lifecycle_blocking_review_ends_run_before_finish(monkeypatch):
    import backend.code_agent as ca
    from backend.agent_runtime.lifecycle import STAGE_IDS

    monkeypatch.setattr(ca, "run_agent", _FakeStageLoop())
    blocker = _fake_reviewer(
        "critical: greet(None) now raises.\nverdict: block")
    steps = [s async for s in ca.run_lifecycle_agent(
        "Add a farewell helper", "mock::smoke-test", db=None,
        user_id=USER, fresh_review=True, fresh_review_runner=blocker)]
    kinds = [s.kind for s in steps]
    review = [s for s in steps if s.kind == "review"]
    assert len(review) == 1
    assert review[0].tool_args["verdict"] == "block"
    assert review[0].tool_args["reviewer"] == "fresh-context"
    assert "Fresh-context review: block" in review[0].content
    assert kinds[-1] == "error"
    assert "Fresh-context review blocked" in steps[-1].content
    completed = [s.stage for s in steps
                 if s.kind == "stage" and s.stage_status == "completed"]
    assert "finish" not in completed  # never marked done
    assert "build" in completed
    assert len(completed) < len(STAGE_IDS)


@pytest.mark.asyncio
async def test_lifecycle_approving_review_completes_all_stages(monkeypatch):
    import backend.code_agent as ca
    from backend.agent_runtime.lifecycle import STAGE_IDS

    monkeypatch.setattr(ca, "run_agent", _FakeStageLoop())
    approver = _fake_reviewer("Looks fine.\nverdict: approve")
    steps = [s async for s in ca.run_lifecycle_agent(
        "Add a farewell helper", "mock::smoke-test", db=None,
        user_id=USER, fresh_review=True, fresh_review_runner=approver)]
    review = [s for s in steps if s.kind == "review"]
    assert len(review) == 1
    assert review[0].tool_args["verdict"] == "approve"
    completed = [s.stage for s in steps
                 if s.kind == "stage" and s.stage_status == "completed"]
    assert completed == list(STAGE_IDS)


@pytest.mark.asyncio
async def test_lifecycle_fresh_review_off_by_default(monkeypatch):
    import backend.code_agent as ca

    monkeypatch.setattr(ca, "run_agent", _FakeStageLoop())
    steps = [s async for s in ca.run_lifecycle_agent(
        "Add a farewell helper", "mock::smoke-test", db=None,
        user_id=USER)]
    assert not any(s.kind == "review" for s in steps)
    assert not any(s.kind == "error" for s in steps)


# ---------------------------------------------------------------------------
# 3. Pre-flight scan (pure)
# ---------------------------------------------------------------------------

def test_preflight_blocks_planted_secret_in_prompt_and_never_echoes_it():
    from backend.enforced_loop import preflight_scan
    scan = preflight_scan(
        f"Use this key to call the API: {PLANTED_SECRET}",
        tool_names=["read_file"])
    assert scan["verdict"] == "block"
    assert scan["blocked"] is True
    assert scan["findings"]
    assert PLANTED_SECRET_VALUE not in json.dumps(scan)
    assert PLANTED_SECRET not in json.dumps(scan)


def test_preflight_blocks_code_and_shell_in_fences():
    from backend.enforced_loop import preflight_scan
    code = preflight_scan(
        "Review this:\n```python\nresult = eval(user_input)\n```")
    assert code["verdict"] == "block"
    assert any("injection-eval" in f["rule"] for f in code["findings"])
    shell = preflight_scan(
        "Run this:\n```sh\nrm -rf /\n```")
    assert shell["verdict"] == "block"
    assert any("shell" in f["surface"] for f in shell["findings"])
    # Prose mentioning eval is not code: no fenced block, no finding.
    prose = preflight_scan("Evaluate the design and tell me what to do next.")
    assert prose["verdict"] == "allow"


def test_preflight_blocks_destructive_planned_writes(tmp_path):
    from backend.enforced_loop import preflight_scan
    root = str(tmp_path)
    outside = preflight_scan("do it", planned_writes=["../escape.txt"],
                             workspace_root=root)
    assert outside["verdict"] == "block"
    assert any(f["rule"] == "preflight/write-outside-workspace"
               for f in outside["findings"])
    secret = preflight_scan("do it", planned_writes=[".env"],
                            workspace_root=root)
    assert secret["verdict"] == "block"
    assert any(f["rule"] == "preflight/secret-filename"
               for f in secret["findings"])
    ssh = preflight_scan("do it", planned_writes=["~/.ssh/config"],
                         workspace_root=root)
    assert ssh["verdict"] == "block"
    inside = preflight_scan("do it", planned_writes=["notes/todo.md"],
                            workspace_root=root)
    assert inside["verdict"] == "allow"


def test_preflight_warns_on_unknown_tool_and_mcp_secret():
    from backend.enforced_loop import preflight_scan
    unknown = preflight_scan("do it", tool_names=["read_file", "no_such_tool"])
    assert unknown["verdict"] == "warn"
    assert unknown["blocked"] is False
    assert any(f["rule"] == "preflight/unknown-tool"
               for f in unknown["findings"])
    mcp = preflight_scan("do it", mcp_config={
        "gh": {"command": "npx", "args": ["-y", "server"],
               "env": {"GH_TOKEN": "ghp_" + "a" * 36}}})
    assert mcp["verdict"] == "block"
    assert "ghp_" + "a" * 36 not in json.dumps(mcp)
    assert preflight_scan("do a normal thing")["verdict"] == "allow"


# ---------------------------------------------------------------------------
# 3b. Pre-flight in the loop (fake provider adapter)
# ---------------------------------------------------------------------------

class _RecordingAdapter:
    """A provider that records calls and returns one final answer."""

    def __init__(self):
        self.calls: list = []

    async def complete_with_tools(self, model_id, messages, tools):  # noqa: ARG002 — fake must keep the real adapter signature
        self.calls.append(model_id)
        message = SimpleNamespace(content="Done.", tool_calls=[])
        choice = SimpleNamespace(message=message, finish_reason="stop",
                                 index=0)
        return SimpleNamespace(id="fake-1", model=model_id,
                               choices=[choice], usage=None)


@pytest.mark.asyncio
async def test_run_agent_preflight_block_never_calls_the_model():
    import backend.code_agent as ca

    adapter = _RecordingAdapter()
    steps = [s async for s in ca.run_agent(
        f"Call the API with {PLANTED_SECRET}", "mock::smoke-test", db=None,
        user_id=USER, provider_adapter=adapter, preflight=True)]
    assert adapter.calls == []
    assert len(steps) == 1 and steps[0].kind == "error"
    assert "Pre-flight scan blocked" in steps[0].content
    assert PLANTED_SECRET_VALUE not in steps[0].content


@pytest.mark.asyncio
async def test_run_agent_preflight_warn_continues_and_off_by_default():
    import backend.code_agent as ca

    adapter = _RecordingAdapter()
    steps = [s async for s in ca.run_agent(
        "Do a normal thing", "mock::smoke-test", db=None, user_id=USER,
        tool_names=["read_file", "no_such_tool"],
        provider_adapter=adapter, preflight=True)]
    assert adapter.calls == ["mock::smoke-test"]
    assert steps[0].kind == "thought"
    assert "Pre-flight scan warnings" in steps[0].content
    assert any(s.kind == "answer" for s in steps)
    # Off by default: the same run without the flag never scans.
    adapter2 = _RecordingAdapter()
    steps2 = [s async for s in ca.run_agent(
        f"Call the API with {PLANTED_SECRET}", "mock::smoke-test", db=None,
        user_id=USER, tool_names=["read_file"],
        provider_adapter=adapter2)]
    assert adapter2.calls == ["mock::smoke-test"]
    assert not any("Pre-flight" in (s.content or "") for s in steps2)


# ---------------------------------------------------------------------------
# 2. Remember step (pure extraction + file store)
# ---------------------------------------------------------------------------

def _steps(*rows):
    return [{"kind": kind, "content": content, **extra}
            for kind, content, extra in rows]


def test_extract_run_lessons_error_recovery_and_learning_line():
    from backend.enforced_loop import extract_run_lessons
    steps = _steps(
        ("tool_call", 'write_file({"path": "greet.py"})',
         {"tool": "write_file", "tool_args": {"path": "greet.py"}}),
        ("error", "write_file failed: permission denied on greet.py", {}),
        ("tool_result", "retried with the workspace path", {}),
        ("answer", "Done.\nLearning: always use workspace-relative paths.",
         {}),
    )
    lessons = extract_run_lessons("Add a helper", steps, "run-abc")
    assert len(lessons) == 2
    learning = next(lesson for lesson in lessons
                    if "workspace-relative" in lesson["title"])
    assert "always use workspace-relative paths" in learning["quote"]
    gotcha = next(lesson for lesson in lessons
                  if lesson["title"].startswith("Recovered"))
    assert "permission denied on greet.py" in gotcha["quote"]
    assert gotcha["quote"] in gotcha["body"]
    # A clean run teaches nothing.
    assert extract_run_lessons("Add a helper", _steps(
        ("thought", "working", {}), ("answer", "Done.", {})), "run-abc") == []
    # The same error twice is one lesson.
    dupes = extract_run_lessons("Add a helper", _steps(
        ("error", "boom", {}), ("error", "boom", {}),
        ("answer", "Done.", {})), "run-abc")
    assert len(dupes) == 1


@pytest.mark.asyncio
async def test_remember_run_stores_quote_backed_lesson_and_is_idempotent(
        tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_LEARNINGS_DIR", str(tmp_path / "learnings"))
    from backend.enforced_loop import remember_run
    from backend.learnings import list_learnings

    steps = _steps(
        ("error", "write_file failed: permission denied on greet.py", {}),
        ("answer", "Done.\nLearning: always use workspace-relative paths.",
         {}),
    )
    first = await remember_run("run-abc", USER, task="Add a helper",
                               steps=steps)
    assert len(first["stored"]) == 2
    assert first["skipped"] == []
    rows = list_learnings(user_id=USER)
    assert len(rows) == 2
    assert all(r["source"] == "run:run-abc" for r in rows)
    assert any("workspace-relative paths" in r["content"] for r in rows)
    # Second call stores nothing twice.
    second = await remember_run("run-abc", USER, task="Add a helper",
                                steps=steps)
    assert second["stored"] == []
    assert len(list_learnings(user_id=USER)) == 2


@pytest.mark.asyncio
async def test_remember_run_disabled_stores_nothing(tmp_path, monkeypatch):
    """There is no remember call when the flag is off: the store stays
    empty. (The route-level half of this is covered by the API test
    below, which posts the same run with remember off.)"""
    monkeypatch.setenv("SANGAM_LEARNINGS_DIR", str(tmp_path / "learnings"))
    from backend.api_routes.code_agent_routes import CodeAgentIn
    from backend.learnings import list_learnings

    assert CodeAgentIn(task="x").remember is False
    assert CodeAgentIn(task="x").preflight is False
    assert CodeAgentIn(task="x").fresh_review is False
    assert list_learnings(user_id=USER) == []


# ---------------------------------------------------------------------------
# 4. Progressive-disclosure measurement (real registry, real injection)
# ---------------------------------------------------------------------------

def test_skill_disclosure_savings_measured_on_real_registry():
    from backend.enforced_loop import skill_disclosure_savings
    from backend.skills.registry import get_registry, progressive_injection

    measured = skill_disclosure_savings()
    assert measured["skill_count"] == len(get_registry().skills)
    assert measured["skill_count"] > 0
    # The measurement is computed from the actual injection output,
    # not a second implementation of it.
    fired = list(get_registry().skills.values())
    assert measured["progressive_chars"] == progressive_injection(
        fired)["total_chars"]
    assert measured["progressive_chars"] <= measured["budget_chars"]
    # Non-vacuity: the real registry carries full bodies, so
    # frontmatter-first must measurably save context.
    assert measured["naive_chars"] > measured["progressive_chars"]
    assert measured["saved_chars"] > 0
    assert measured["saved_pct"] > 0


def test_skill_disclosure_savings_zero_when_nothing_to_hide():
    from backend.enforced_loop import skill_disclosure_savings

    class _Skill:
        def __init__(self, name, description, body):
            self.name = name
            self.description = description
            self.prompt_template = body
            self.reference_files = []

    # One skill, no other bodies: progressive injection keeps its body
    # (it is the invoked one), so the saving is small but the
    # measurement still reports the real numbers, not a guess.
    one = [_Skill("solo", "d", "body")]
    measured = skill_disclosure_savings(one)
    assert measured["skill_count"] == 1
    assert measured["progressive_chars"] > 0
    assert measured["saved_chars"] >= 0


# ---------------------------------------------------------------------------
# API: review / remember endpoints + verdict on GET /runs/{id}
# ---------------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p337.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p337_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_run(client, headers, steps, title="Add a farewell helper"):
    r = client.post("/api/runs", headers=headers, json={
        "kind": "code-agent", "title": title, "model": "mock::smoke-test",
        "status": "done", "tokens": 10, "cost_usd": 0.0, "steps": steps})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _enable_mock(monkeypatch):
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")


def test_review_verdict_visible_on_get_run(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    run_id = _seed_run(client, headers, [
        {"kind": "tool_call", "tool": "edit_file",
         "content": 'edit_file({"path": "greet.py"})',
         "tool_args": {"path": "greet.py"}},
        {"kind": "done", "content": "Implemented farewell()."},
        {"kind": "review",
         "content": "Fresh-context review: block — 1 blocking finding(s)\n"
                    "- critical: greet(None) now raises.",
         "tool_args": {"verdict": "block",
                       "findings": [{"severity": "critical",
                                     "text": "greet(None) now raises."}],
                       "reviewer": "fresh-context"}},
    ])
    body = client.get(f"/api/runs/{run_id}", headers=headers).json()
    assert body["review_verdict"]["verdict"] == "block"
    assert body["review_verdict"]["findings"][0]["text"] == "greet(None) now raises."
    # An unreviewed run honestly reports no verdict.
    plain_id = _seed_run(client, headers, [
        {"kind": "done", "content": "Done."}], title="Plain run")
    assert client.get(f"/api/runs/{plain_id}",
                      headers=headers).json()["review_verdict"] is None


def test_review_endpoint_runs_fresh_reviewer_and_records_verdict(
        tmp_path, monkeypatch):
    _enable_mock(monkeypatch)
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    run_id = _seed_run(client, headers, [
        {"kind": "tool_call", "tool": "edit_file",
         "content": 'edit_file({"path": "greet.py"})',
         "tool_args": {"path": "greet.py"}},
        {"kind": "done", "content": "Implemented farewell()."},
    ])
    r = client.post(f"/api/runs/{run_id}/review", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    # The mock provider's canned reply carries no verdict marker, so
    # the endpoint honestly records "unknown" — it never invents a
    # pass. The verdict is recorded on the run either way.
    assert body["verdict"] == "unknown"
    assert body["fresh_context"] is True
    assert body["status_unchanged"] == "done"
    after = client.get(f"/api/runs/{run_id}", headers=headers).json()
    assert after["review_verdict"]["verdict"] == "unknown"
    assert any(s["kind"] == "review" for s in after["steps"])
    assert client.post("/api/runs/run-nope/review",
                       headers=headers).status_code == 404


def test_remember_endpoint_stores_lesson_and_is_idempotent(
        tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_LEARNINGS_DIR", str(tmp_path / "learnings"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    run_id = _seed_run(client, headers, [
        {"kind": "error",
         "content": "write_file failed: permission denied on greet.py"},
        {"kind": "answer",
         "content": "Done.\nLearning: always use workspace-relative paths."},
    ])
    r = client.post(f"/api/runs/{run_id}/remember", headers=headers)
    assert r.status_code == 200, r.text
    assert len(r.json()["stored"]) == 2
    again = client.post(f"/api/runs/{run_id}/remember", headers=headers)
    assert again.json()["stored"] == []
    listed = client.get("/api/learnings", headers=headers).json()["learnings"]
    assert len(listed) == 2
    assert all(item["source"] == f"run:{run_id}" for item in listed)
    # A clean run remembers nothing.
    clean_id = _seed_run(client, headers, [
        {"kind": "done", "content": "Done."}], title="Clean run")
    assert client.post(f"/api/runs/{clean_id}/remember",
                       headers=headers).json()["stored"] == []
    assert client.post("/api/runs/run-nope/remember",
                       headers=headers).status_code == 404


def test_code_agent_run_preflight_blocks_secret_and_remember_flag(
        tmp_path, monkeypatch):
    _enable_mock(monkeypatch)
    monkeypatch.setenv("SANGAM_LEARNINGS_DIR", str(tmp_path / "learnings"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    # Pre-flight block: the run is recorded as errored, never executed.
    r = client.post("/api/code-agent/run", headers=headers, json={
        "task": f"Call the API with {PLANTED_SECRET}",
        "model": "mock::smoke-test", "preflight": True})
    assert r.status_code == 200, r.text
    assert "Pre-flight scan blocked" in r.text
    assert PLANTED_SECRET_VALUE not in r.text
    runs = client.get("/api/runs", headers=headers).json()["runs"]
    errored = [run for run in runs if run["status"] == "error"]
    assert errored, runs
    assert "Pre-flight scan blocked" in (errored[0].get("error") or "")
    # Remember on: the mock reply echoes the task's Learning line and
    # the remember step stores it. Remember off: nothing is stored.
    task = ("Add a helper.\n"
            "Learning: always use workspace-relative paths.")
    r = client.post("/api/code-agent/run", headers=headers, json={
        "task": task, "model": "mock::smoke-test", "remember": True})
    assert r.status_code == 200, r.text
    assert "Learning: always use workspace-relative paths." in r.text
    learned = client.get("/api/learnings", headers=headers).json()["learnings"]
    assert len(learned) == 1
    assert "workspace-relative paths" in learned[0]["content"]
    r = client.post("/api/code-agent/run", headers=headers, json={
        "task": task, "model": "mock::smoke-test"})
    assert r.status_code == 200, r.text
    assert len(client.get("/api/learnings",
                          headers=headers).json()["learnings"]) == 1
    # fresh_review without lifecycle is a 422.
    r = client.post("/api/code-agent/run", headers=headers, json={
        "task": "hi", "model": "mock::smoke-test", "fresh_review": True})
    assert r.status_code == 422, r.text
