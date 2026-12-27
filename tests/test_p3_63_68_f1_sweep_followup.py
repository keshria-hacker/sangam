"""Phase 3 P3-63-68-F1: sweep follow-up — three genuine gaps fixed.

* Gap 1 — the team-run form's Persistent checkbox could never succeed:
  the API needs criteria for persistent runs but the form sent none.
  The form now collects evidence goals (`Step -> verify: check` lines)
  and sends them as ``criteria`` when Persistent is ticked.
* Gap 2 — the Runs detail gate panel hid the typed decision for a
  waiting run. ``derive_run_board`` now attaches the latest recorded
  decision (question, probabilities, threshold, routing) to the
  waiting dict; the gate panel renders it.
* Gap 3 — the hunt panel could never finish a campaign: it sent ``{}``
  for learn, but the route needs ``payload.approach`` + ``payload.outcome``,
  and the panel masked the 422 with a generic message. The panel now
  collects approach + outcome and surfaces the real error.
"""

from __future__ import annotations

import asyncio
import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.team_pipeline as pipeline_mod  # noqa: E402
from backend.run_board import derive_run_board  # noqa: E402
from backend.team_pipeline import validate_verdict  # noqa: E402

# ---------------------------------------------------------------------------
# Gap 1 — team form payload shape (persistent + criteria)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "FEATURE_MULTI_AGENT", True)
    yield


def _verdict(value="pass", findings=None, run_ref="run-test"):
    return validate_verdict(
        {
            "verdict": value,
            "findings": findings or [],
            "reviewer_role": "reviewer",
            "stage": "verify",
            "run_ref": run_ref,
        }
    )


def _team_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app

    monkeypatch.setattr(settings, "FEATURE_MULTI_AGENT", True)
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _team_auth(client):
    creds = {"username": "p36368f1_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = (
        resp.json()
        if resp.status_code == 201
        else client.post("/api/auth/login", json=creds).json()
    )
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _install_fakes(monkeypatch, verdicts):
    """Fake stage runner + reviewer: deterministic, no model calls.

    Every stage output repeats one >= 4-word line so the
    skill-proposal path has a recurring pattern — and so a criterion
    whose verify text is that line is genuinely met in the trace.
    """
    queue = list(verdicts)

    async def fake_stage(stage, context, *, team_id=None, model_id=None, db=None, user_id=None):
        return f"{stage} output\nUse the shared cache for every lookup"

    async def fake_reviewer(stage_output, *, run_ref, model_id=None, db=None, user_id=None):
        value = queue.pop(0) if queue else "pass"
        return (
            _verdict(value, run_ref=run_ref)
            if value == "pass"
            else _verdict(
                value,
                [{"severity": "major", "claim": "the execute output is incomplete"}],
                run_ref=run_ref,
            )
        )

    monkeypatch.setattr(pipeline_mod, "default_stage_runner", fake_stage)
    monkeypatch.setattr(pipeline_mod, "default_reviewer", fake_reviewer)


def _run_pipeline(client, headers, **overrides):
    payload = {"briefing": "Build a small feature", "model": "test-model"}
    payload.update(overrides)
    return client.post("/api/teams/pipeline", json=payload, headers=headers)


def test_team_form_persistent_payload_with_criteria_succeeds(tmp_path, monkeypatch):
    """The form's payload shape: persistent + one parsed criterion.

    The verify text is the line every fake stage output repeats, so
    the evidence goal is genuinely met in the recorded trace and the
    persistent run finishes done — the checkbox path that used to
    fail with 'persistent mode needs at least one evidence-goal
    criterion' now works end to end.
    """
    _install_fakes(monkeypatch, ["pass"])
    client = _team_client(tmp_path, monkeypatch)
    headers = _team_auth(client)
    resp = _run_pipeline(
        client,
        headers,
        persistent=True,
        criteria=[{"step": "Add the helper", "verify": "Use the shared cache for every lookup"}],
    )
    assert resp.status_code == 200, resp.text
    summary = resp.json()
    assert summary["status"] == "done"
    assert summary["unmet_goals"] == []


def test_team_form_persistent_payload_with_empty_verify_is_422(tmp_path, monkeypatch):
    """A criterion with an empty verify check is rejected, not stored.

    The form never sends such a line (it refuses client-side), but the
    API is the backstop: an empty verify would score as unmet forever.
    """
    _install_fakes(monkeypatch, ["pass"])
    client = _team_client(tmp_path, monkeypatch)
    headers = _team_auth(client)
    resp = _run_pipeline(
        client, headers, persistent=True, criteria=[{"step": "Add the helper", "verify": ""}]
    )
    assert resp.status_code == 422


def test_team_form_non_persistent_payload_without_criteria_succeeds(tmp_path, monkeypatch):
    """Unticked Persistent sends no criteria and still succeeds."""
    _install_fakes(monkeypatch, ["pass"])
    client = _team_client(tmp_path, monkeypatch)
    headers = _team_auth(client)
    resp = _run_pipeline(client, headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "done"


# ---------------------------------------------------------------------------
# Gap 2 — the waiting run's gate panel carries the typed decision
# ---------------------------------------------------------------------------

_DECISION = {
    "id": "dec-test",
    "question": "Is this shell command safe to auto-apply without asking the user?",
    "question_type": "yes-no",
    "allowed_answers": ["yes", "no"],
    "probabilities": {"yes": 0.0, "no": 0.0, "unknown": 1.0},
    "unknown_probability": 1.0,
    "abstained": True,
    "confidence": 0.0,
    "threshold_applied": 0.5,
    "engine": "provider",
    "outcome": "routed-to-human",
}


def _decision_steps(decision=None):
    steps = [
        {"kind": "thought", "content": "checking the command", "ts": "2026-12-10T00:00:01+00:00"},
    ]
    if decision is not None:
        steps.append(
            {
                "kind": "decision",
                "content": "Typed decision dec-test: Is this shell command safe "
                "to auto-apply without asking the user? — yes 0.00 · "
                "no 0.00 · unknown 1.00; confidence 0.00 vs threshold "
                "0.50 → routed-to-human — abstained (engine: provider).",
                "tool_name": "run_bash",
                "tool_args": {"decision": decision},
                "ts": "2026-12-10T00:00:02+00:00",
            }
        )
    steps.append(
        {
            "kind": "approval_needed",
            "content": 'Approval needed: run_bash({"command": "rm -rf ./build"})',
            "tool": "run_bash",
            "approval_id": "appr-1",
            "ts": "2026-12-10T00:00:03+00:00",
        }
    )
    return steps


def _board(steps, **kwargs):
    params = {
        "run_id": "run-test",
        "kind": "code-agent",
        "title": "Please run this shell command",
        "model": "mock::smoke-test",
        "status": "running",
        "tokens": 120,
        "cost_usd": 0.004,
    }
    params.update(kwargs)
    return derive_run_board(steps, **params)


def test_board_waiting_carries_typed_decision():
    """The gate panel's waiting dict carries the decision record.

    This is the sweep's check 6c at the board level: the question,
    the full distribution, the applied threshold and the routing are
    on the waiting record, so the panel can show them once the live
    log is gone.
    """
    pending = [
        {
            "id": "appr-1",
            "run_id": "run-test",
            "tool": "run_bash",
            "status": "pending",
            "reason": None,
            "summary": {"argument_count": 1, "fields": ["command"]},
        }
    ]
    board = _board(_decision_steps(_DECISION), pending_approvals=pending)
    waiting = board["waiting"]
    assert waiting is not None
    assert waiting["approval_id"] == "appr-1"
    decision = waiting.get("decision")
    assert decision is not None
    assert decision["question"] == _DECISION["question"]
    assert decision["probabilities"] == {"yes": 0.0, "no": 0.0, "unknown": 1.0}
    assert decision["threshold_applied"] == 0.5
    assert decision["outcome"] == "routed-to-human"
    assert decision["abstained"] is True
    assert decision["confidence"] == 0.0
    text = waiting.get("decision_text") or ""
    assert "Typed decision" in text
    assert "unknown 1.00" in text
    assert "vs threshold 0.50" in text
    assert "routed-to-human" in text


def test_board_waiting_without_decision_attaches_nothing():
    """A wait the policy itself asked for carries no decision.

    No decision was consulted, so the panel shows what it showed
    before — nothing is invented to fill the gap.
    """
    pending = [
        {
            "id": "appr-1",
            "run_id": "run-test",
            "tool": "run_bash",
            "status": "pending",
            "reason": None,
            "summary": {"argument_count": 1, "fields": ["command"]},
        }
    ]
    board = _board(_decision_steps(None), pending_approvals=pending)
    assert board["waiting"] is not None
    assert "decision" not in board["waiting"]
    assert "decision_text" not in board["waiting"]


def test_board_ignores_malformed_decision_steps():
    """A decision step without a dict decision (or without a question)
    is not a decision record — the board never crashes on it."""
    steps = _decision_steps({"id": "dec-bad"})
    steps.append({"kind": "decision", "content": "noise", "tool_args": {"decision": "not-a-dict"}})
    pending = [
        {
            "id": "appr-1",
            "run_id": "run-test",
            "tool": "run_bash",
            "status": "pending",
            "reason": None,
            "summary": {},
        }
    ]
    board = _board(steps, pending_approvals=pending)
    assert "decision" not in board["waiting"]


def test_board_latest_decision_wins():
    """Two decision steps: the latest one is the wait's decision."""
    older = dict(_DECISION, id="dec-old", outcome="acted")
    steps = _decision_steps(older)
    steps.insert(
        -1,
        {
            "kind": "decision",
            "content": "Typed decision dec-test",
            "tool_name": "run_bash",
            "tool_args": {"decision": _DECISION},
            "ts": "2026-12-10T00:00:02+00:00",
        },
    )
    pending = [
        {
            "id": "appr-1",
            "run_id": "run-test",
            "tool": "run_bash",
            "status": "pending",
            "reason": None,
            "summary": {},
        }
    ]
    board = _board(steps, pending_approvals=pending)
    assert board["waiting"]["decision"]["id"] == "dec-test"
    assert board["waiting"]["decision"]["outcome"] == "routed-to-human"


# ---------------------------------------------------------------------------
# Gap 3 — hunt learn advance from the panel's payload shape
# ---------------------------------------------------------------------------

USER = "p36368f1_hunt_user"

SQLI_AND_EVAL_CODE = (
    "def get_user(name):\n"
    "    q = f\"SELECT * FROM users WHERE name = '{name}'\"\n"
    "    return cursor.execute(q).fetchall()\n"
    "result = eval(user_input)\n"
)


def _hunt_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def hunt_env(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    return {"client": _hunt_client(tmp_path, monkeypatch)}


def _hunt_auth(client, username=USER):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _create_campaign(client, headers, name="demo hunt"):
    r = client.post(
        "/api/hunt-campaigns",
        json={"name": name, "scope": {"kind": "own-code", "target": "mainfiles/backend"}},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _approve_engagement(client, headers, cid):
    """RAA-G: probe stages need a shown + approved plan first."""
    r = client.post(f"/api/hunt-campaigns/{cid}/engagement-plan", json={
        "confirm_own_or_authorized": True,
        "confirm_no_third_party": True,
        "confirm_defensive_only": True,
        "checks": ["static-scan", "poc-validate"],
        "stop_conditions": "Stop at the first confirmed problem.",
    }, headers=headers)
    assert r.status_code == 200, r.text
    plan_hash = r.json()["engagement"]["plan_hash"]
    r = client.post(
        f"/api/hunt-campaigns/{cid}/engagement-plan/approve",
        json={"confirm": True, "plan_hash": plan_hash}, headers=headers)
    assert r.status_code == 200, r.text


def _advance(client, headers, cid, stage, payload=None):
    if stage in ("surface", "hunt", "validate"):
        _approve_engagement(client, headers, cid)
    return client.post(
        f"/api/hunt-campaigns/{cid}/advance",
        json={"to_stage": stage, "payload": payload or {}},
        headers=headers,
    )


def _walk_to_submit(client, headers, cid):
    """The panel's own walk: create -> ... -> submit, exactly the
    stages the Dev & QA panel advances through before learn."""
    scan_payload = {"code": SQLI_AND_EVAL_CODE, "filename": "app.py"}
    r = _advance(
        client,
        headers,
        cid,
        "sync",
        {"endpoints": [{"kind": "file", "identifier": "mainfiles/backend/api.py"}]},
    )
    assert r.status_code == 200, r.text
    r = _advance(client, headers, cid, "brain-init", {"endpoints": []})
    assert r.status_code == 200, r.text
    r = _advance(client, headers, cid, "analyze", {"note": "API first"})
    assert r.status_code == 200, r.text
    r = _advance(client, headers, cid, "surface", scan_payload)
    assert r.status_code == 200, r.text
    r = _advance(client, headers, cid, "hunt", scan_payload)
    assert r.status_code == 200, r.text
    r = _advance(client, headers, cid, "validate", scan_payload)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/hunt-campaigns/{cid}/triage", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["passed"] == 2
    detail = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    links = [f["id"] for f in detail["findings"]]
    r = client.post(f"/api/hunt-campaigns/{cid}/chains", json={"links": links}, headers=headers)
    assert r.status_code == 201, r.text
    r = _advance(client, headers, cid, "chain", {"links": links})
    assert r.status_code == 200, r.text
    r = _advance(client, headers, cid, "report")
    assert r.status_code == 200, r.text
    r = _advance(client, headers, cid, "dupcheck")
    assert r.status_code == 200, r.text
    r = _advance(client, headers, cid, "submit")
    assert r.status_code == 200, r.text


def test_hunt_learn_advance_from_panel_payload_shape(hunt_env):
    """The panel's learn payload (approach + outcome) finishes the
    campaign — the advance that used to fail with the generic
    'Advance failed' message now reaches learn from the UI's shape."""
    client = hunt_env["client"]
    headers = _hunt_auth(client)
    cid = _create_campaign(client, headers)["id"]
    _walk_to_submit(client, headers, cid)
    r = _advance(
        client, headers, cid, "learn", {"approach": "scan then PoC then gate", "outcome": "done"}
    )
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/hunt-campaigns/{cid}", headers=headers).json()
    assert detail["current_stage"] == "learn"
    assert detail["status"] == "done"
    assert len(detail["learn"]) == 1
    assert detail["learn"][0]["approach"] == "scan then PoC then gate"
    assert detail["learn"][0]["outcome"] == "done"


def test_hunt_learn_advance_without_approach_or_outcome_is_422(hunt_env):
    """Learn without approach/outcome is a 422 with the real reason.

    The panel used to mask this 422 behind 'Advance failed. Surface,
    hunt and validate need code in the Security review box.' — the
    route's own detail is the message the panel now surfaces.
    """
    client = hunt_env["client"]
    headers = _hunt_auth(client)
    cid = _create_campaign(client, headers)["id"]
    _walk_to_submit(client, headers, cid)
    for payload in ({}, {"approach": "scan then PoC then gate"}, {"outcome": "done"}):
        r = _advance(client, headers, cid, "learn", payload)
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == (
            "Add what you tried and what happened first — "
            "both are needed to finish learning")
