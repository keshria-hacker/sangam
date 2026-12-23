"""P51B117-A — http.js generic fallback + in-stream run errors plain.

Probed at base 0efc799ff: http.js plainFieldMessage rebuilt
the jargon 116-A removed ("Milestone id is required.",
"Top p must be a number.", "Q is too long") and echoed a
typed dictionary key ("SECRETXYZ is required."); its generic
422 and the auth/preferences copies said "Check the fields".
In-stream run errors: a code-agent/agent/custom-agent run
whose loop raised mid-stream truncated with no error or end
event, and the raw exception ("psycopg2 SECRETXYZ /home/x/
.env ...") was recorded in Runs; an error step streamed raw
("LLM call failed: SECRETXYZ ..."); worktree isolation,
team specialist/synthesis and unknown-team errors echoed
raw/typed values; budget refusals/warnings said "Budget
hard stop"/"warn-only" with internal ids; the custom-agent
budget-warning frame never terminated (literal \\n\\n).
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("SECRETXYZ", "LLM", "psycopg", "/home/", ".env",
           "hard stop", "warn-only", "worst-case", "worktree",
           "client disconnected", "Check the fields",
           "specialist", "Synthesis failed", "Empty response",
           "Unknown team:", "token cap", "spend cap",
           "Error storm", "Loop detected", "Tool budget",
           "Budget exceeded", "NOT executed", "POST /api",
           "output length limit", "content filter)",
           "response stream ended")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_plain_run_error_shapes_and_stored():
    from backend.run_history import (
        plain_run_error,
        plain_stored_run_error,
        step_to_dict,
    )

    cases = [
        (RuntimeError("request timed out SECRETXYZ"), "too long"),
        (RuntimeError("connection refused SECRETXYZ"), "could not reach"),
        (RuntimeError("429 rate limit SECRETXYZ"), "limiting requests"),
        (RuntimeError("insufficient_quota SECRETXYZ"), "billing"),
        (RuntimeError("invalid api key SECRETXYZ"), "Settings"),
        (RuntimeError("model not found SECRETXYZ"), "not available"),
        (RuntimeError("psycopg2 SECRETXYZ /home/x/.env exploded"),
         "something went wrong in Sangam"),
        ("client disconnected", "page was closed"),
        ("unknown team", "That team could not be found"),
    ]
    for exc, needle in cases:
        assert needle in _plain(plain_run_error(exc))
    # Authored plain + run evidence pass; raw stored reworded.
    assert plain_stored_run_error(
        "That plan was already decided.") == \
        "That plan was already decided."
    evidence = "Pre-flight scan blocked this run:\n- finding"
    assert plain_stored_run_error(evidence) == evidence
    _plain(plain_stored_run_error(
        "LLM call failed: SECRETXYZ raw provider text"))
    _plain(plain_stored_run_error("Budget hard stop: SECRETXYZ"))
    step = step_to_dict(SimpleNamespace(
        kind="error", content="LLM call failed: SECRETXYZ"))
    _plain(step["content"])
    done = step_to_dict(SimpleNamespace(kind="done", content="Done."))
    assert done["content"] == "Done."


def test_breaker_and_budget_words_plain():
    from backend.run_guardrails import CircuitBreaker, _verdict_for_row

    breaker = CircuitBreaker(max_tokens=10)
    _plain(breaker.check_budgets(10, None))
    breaker = CircuitBreaker(max_cost_usd=1.0)
    _plain(breaker.check_budgets(0, 1.0))
    breaker = CircuitBreaker(error_storm_limit=1)
    _plain(breaker.record_error())
    breaker = CircuitBreaker(loop_threshold=1)
    _plain(breaker.record_tool_call("SECRETXYZ", {}))

    def row(**kw):
        base = {"id": "SECRETXYZ", "hard_stop": True,
                "token_cap": 10, "cost_cap_usd": 1.0,
                "spent_tokens": 10, "spent_cost_usd": 0.0,
                "warn_fraction": 0.8}
        return SimpleNamespace(**{**base, **kw})

    refused = _verdict_for_row(row(), "agent", "SECRETXYZ", 5, 0.1)
    assert not refused.allowed
    _plain(refused.reason)
    estimate = _verdict_for_row(
        row(spent_tokens=9), "global", None, 5, 0.1)
    assert not estimate.allowed
    _plain(estimate.reason)
    warned = _verdict_for_row(
        row(hard_stop=False, spent_tokens=9), "global", None, 5, 0.1)
    assert warned.allowed and warned.warning
    _plain(warned.warning)
    invalid = _verdict_for_row(
        row(token_cap=float("nan")), "global", None, 5, 0.1)
    assert not invalid.allowed
    _plain(invalid.reason)


def test_team_engine_errors_plain(monkeypatch):
    from backend import llm
    from backend.teams.runner import TeamError, run_team
    from backend.teams.streaming import stream_team_run

    async def boom(*args, **kwargs):
        raise RuntimeError("SECRETXYZ specialist exploded")
        yield  # pragma: no cover

    monkeypatch.setattr(llm, "stream_completion", boom)

    async def collect():
        return [event async for event in stream_team_run(
            "research", "task", "m", None, user_id="u1")]

    events = asyncio.run(collect())
    errors = [e["error"] for e in events if "error" in e]
    assert errors and all(_plain(e) for e in errors)
    result = asyncio.run(run_team("research", "task", "m", None))
    _plain(result.error)
    assert all(_plain(r.error) for r in result.specialists)
    for team_id, task, model in (("SECRETXYZ", "x", "m"),
                                 ("research", " ", "m"),
                                 ("research", "x", "")):
        try:
            asyncio.run(run_team(team_id, task, model, None))
        except TeamError as exc:
            _plain(str(exc))
        else:  # pragma: no cover
            raise AssertionError("expected TeamError")


def test_http_js_fallback_plain_no_echo():
    http = (_ROOT / "mainfiles/frontend/js/shared/http.js").read_text(encoding="utf-8")
    for rel in ("mainfiles/frontend/js/features/auth/auth.js",
                "mainfiles/frontend/js/features/settings/"
                "preferences_section.js"):
        assert "Check the fields" not in (_ROOT / rel).read_text(encoding="utf-8")
    assert "Check the fields" not in http
    assert "response stream ended unexpectedly" not in http
    node = shutil.which("node")
    if not node:
        return
    script = """
import {plainApiMessage} from './mainfiles/frontend/js/shared/http.js';
const cases = [
 [422,'Request validation failed','x',[{loc:['body','SECRETXYZ'],msg:'Field required'}]],
 [422,'Request validation failed','x',[{loc:['body','milestone_id'],msg:'Field required'}]],
 [422,null,'x',[{loc:['body','title'],msg:'String should have at most 200 characters'}]],
 [422,null,'x',[{loc:['body','q'],msg:'String should have at least 2 characters'}]],
 [422,null,'x',[{loc:['body','top_p'],msg:'Input should be a valid number'}]],
 [422,'Request validation failed','x',[]],
 [422,'Choose a milestone.','x',[{loc:['body','milestone_id'],msg:'Field required'}]],
 [500,'Internal Server Error','Internal Server Error'],
];
for (const c of cases) console.log(plainApiMessage(...c));
"""
    out = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60,
        check=True).stdout.strip().splitlines()
    assert out == [
        "Something needed is missing. Fill it in and try again.",
        "Something needed is missing. Fill it in and try again.",
        "That is too long — use at most 200 characters.",
        "That is too short — use at least 2 characters.",
        "That must be a number.",
        "That could not be accepted. Check what you entered "
        "and try again.",
        "Choose a milestone.",
        "Something went wrong in Sangam. Try again.",
    ], out


def test_run_streams_error_event_plain_and_valid_unchanged(
        tmp_path, monkeypatch):
    from backend.code_agent import AgentStep
    from backend.config import settings
    from backend.database import (
        Base,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b117a.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    data = client.post(
        "/api/auth/register",
        json={"username": "p51b117a_user",
              "password": "StrongPass123!"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    from backend.api_routes import agents_routes
    from backend.api_routes import code_agent_routes as code_routes

    async def explode(*args, **kwargs):
        yield AgentStep(kind="thought", content="starting")
        raise RuntimeError("psycopg2 SECRETXYZ /home/x/.env exploded")

    async def error_step(*args, **kwargs):
        yield AgentStep(
            kind="error",
            content="LLM call failed: SECRETXYZ raw provider text")

    async def fine(*args, **kwargs):
        yield AgentStep(kind="answer", content="All done.")

    def events(response):
        assert response.status_code == 200, response.text
        return [json.loads(line[6:]) for line in
                response.text.splitlines()
                if line.startswith("data: {")]

    monkeypatch.setattr(code_routes, "run_code_agent", explode)
    got = events(client.post(
        "/api/code-agent/run", headers=headers,
        json={"task": "x", "model": "m"}))
    assert [e["kind"] for e in got][-2:] == ["error", "end"], got
    _plain(got[-2]["content"])

    monkeypatch.setattr(code_routes, "run_code_agent", error_step)
    got = events(client.post(
        "/api/code-agent/run", headers=headers,
        json={"task": "x", "model": "m"}))
    assert [e["kind"] for e in got][-2:] == ["error", "end"], got
    _plain(got[-2]["content"])

    monkeypatch.setattr(code_routes, "run_agent", explode)
    got = events(client.post(
        "/api/agent/run", headers=headers,
        json={"message": "hi", "model": "m", "tools": []}))
    assert [e["kind"] for e in got][-2:] == ["error", "end"], got
    _plain(got[-2]["content"])

    created = client.post(
        "/api/agents", headers=headers,
        json={"name": "Probe", "model_id": "m"})
    assert created.status_code == 200, created.text
    agent_id = created.json()["id"]
    monkeypatch.setattr(agents_routes, "run_agent", explode)
    got = events(client.post(
        f"/api/agents/{agent_id}/run", headers=headers,
        json={"task": "hi"}))
    assert [e["kind"] for e in got][-2:] == ["error", "end"], got
    _plain(got[-2]["content"])

    # Valid run unchanged; recorded errors plain, no raw text.
    monkeypatch.setattr(code_routes, "run_code_agent", fine)
    got = events(client.post(
        "/api/code-agent/run", headers=headers,
        json={"task": "x", "model": "m"}))
    assert any(e["kind"] == "answer"
               and e["content"] == "All done." for e in got)
    assert got[-1]["kind"] == "end"
    runs = client.get("/api/runs", headers=headers)
    assert runs.status_code == 200, runs.text
    for run in runs.json()["runs"]:
        if run.get("error"):
            _plain(run["error"])
    assert "SECRETXYZ" not in runs.text

    # Unknown team: plain, typed value not echoed.
    refused = client.post(
        "/api/teams/run/stream", headers=headers,
        json={"team_id": "SECRETXYZ", "task": "x", "model": "m"})
    assert refused.status_code == 404, refused.text
    _plain(refused.json()["detail"])


def test_record_pin():
    # Suite Y1 re-pin: per-batch doc literals expired at the
    # development-one freeze (deleted batch records are history,
    # never re-added). Durable current-truth invariants only.
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    def read(rel):
        return (root / rel).read_text(encoding="utf-8")
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one" in state
    assert "729 Implemented / 4 Partially / 0 Not implemented of 733" in state
    assert "454,508 / 455,000" in state
    assert "No push" in state and "no ZIP" in state
    index = read("docs/README.md")
    assert "729 Implemented / 4 Partially" in index
    assert "planning/CURRENT_STATE.md" in index
    assert "Where things live" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
