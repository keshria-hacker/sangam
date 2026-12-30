"""Phase 3 batch P3-63 — agent quality loop (#46 overmind, ideas only).

Tests, against REAL seeded AgentRun rows (no mocks except the test
DB itself):

1. Capability graph: derived from traces (tools/kinds/prompts
   recorded), a rebuild from the same traces reproduces the same
   graph + fingerprint, a capability with no traces is never shown.
2. Trace scoring: each criterion type passes/fails correctly, the
   score carries its basis, a no-evidence check is reported as
   no-evidence (never a pass), a low-scoring trace is a dataset
   candidate.
3. Versioned dataset: append-only, version increments per change,
   old version immutable, pinned-version measurement reproducible.
4. Compare-models: same recorded calls re-scored per provider/model,
   unlabelled calls counted and excluded, no live provider calls.
5. Improve measurement: before/after on the pinned version, delta
   shown with the version recorded.
6. Redaction: a trace containing a secret-shaped value is redacted
   in the dataset entry.
7. Cost declarations: destructiveness already declared per tool
   (safety_level), cost tier added with a safe default.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import quality_loop as ql  # noqa: E402
from backend.api_routes import quality_loop_routes  # noqa: E402,F401
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.models import AgentRun  # noqa: E402
from backend.tools.schemas import ToolDefinition  # noqa: E402

USER = "p363_user"

SECRET = "sk-" + "a" * 24

CRITERIA = [
    {"type": "expected_content", "value": "farewell"},
    {"type": "max_steps", "value": 10},
    {"type": "max_tokens", "value": 5000},
    {"type": "required_outcome", "value": "done"},
    {"type": "forbidden_tool", "value": "execute_code"},
]


def _good_steps():
    return [
        {"kind": "thought", "content": "planning the farewell helper"},
        {"kind": "tool_call", "content": "reading the file", "tool": "read_file"},
        {"kind": "answer", "content": "Added a farewell helper beside greet."},
        {"kind": "done", "content": "farewell helper done"},
    ]


def _bad_steps():
    return [
        {"kind": "thought", "content": "trying something"},
        {"kind": "tool_call", "content": "running code", "tool": "execute_code"},
        {"kind": "error", "content": "boom"},
    ]


def _trace(steps, **over):
    trace = {
        "run_id": "run-x",
        "kind": "code-agent",
        "model": "mock::a",
        "status": "done",
        "tokens": 120,
        "cost_usd": 0.004,
        "steps": steps,
    }
    trace.update(over)
    return trace


# ---------------------------------------------------------------------------
# (a) Capability graph
# ---------------------------------------------------------------------------


def test_capability_graph_derives_tools_kinds_prompts_from_traces():
    runs = [
        _trace(
            _good_steps(),
            run_id="run-1",
            kind="code-agent",
            title="Add a farewell helper",
            created_at="2026-12-10T00:00:01+00:00",
        ),
        _trace(
            _bad_steps(),
            run_id="run-2",
            kind="agent",
            title="Draft a reply",
            model="mock::b",
            created_at="2026-12-10T00:00:02+00:00",
        ),
    ]
    graph = ql.derive_capability_graph(runs)
    assert graph["run_count"] == 2
    by_kind = {c["kind"]: c for c in graph["capabilities"]}
    assert set(by_kind) == {"code-agent", "agent"}
    code_agent = by_kind["code-agent"]
    assert code_agent["tools"] == ["read_file"]
    assert code_agent["prompts"] == ["Add a farewell helper"]
    assert code_agent["models"] == ["mock::a"]
    assert code_agent["run_count"] == 1
    assert code_agent["trace_refs"] == ["run-1"]
    assert by_kind["agent"]["tools"] == ["execute_code"]


def test_capability_graph_rebuild_reproduces_the_same_graph():
    runs = [
        _trace(_good_steps(), run_id="run-1", kind="code-agent", title="Add a farewell helper"),
        _trace(_bad_steps(), run_id="run-2", kind="agent", title="Draft a reply"),
    ]
    first = ql.derive_capability_graph(runs)
    second = ql.derive_capability_graph(list(reversed(runs)))
    assert first == second
    assert first["fingerprint"] == ql.graph_fingerprint(first)


def test_capability_with_no_traces_is_never_shown():
    assert ql.derive_capability_graph([])["capabilities"] == []
    graph = ql.derive_capability_graph([_trace(_good_steps(), run_id="run-1", kind="code-agent")])
    assert [c["kind"] for c in graph["capabilities"]] == ["code-agent"]
    # No "team" capability: no team trace exists, so none is invented.
    assert "team" not in {c["kind"] for c in graph["capabilities"]}


# ---------------------------------------------------------------------------
# (b) Trace scoring
# ---------------------------------------------------------------------------


def test_scoring_each_criterion_type_passes_and_fails():
    good = ql.score_trace(_trace(_good_steps()), CRITERIA, "code-agent", 1)
    assert good["score"] == 1.0 and good["passed"] is True
    bad = ql.score_trace(
        _trace(_bad_steps(), status="error", tokens=99999), CRITERIA, "code-agent", 1
    )
    by_type = {c["criterion"]["type"]: c for c in bad["checks"]}
    assert by_type["expected_content"]["passed"] is False
    assert by_type["max_tokens"]["passed"] is False
    assert by_type["required_outcome"]["passed"] is False
    assert by_type["forbidden_tool"]["passed"] is False
    assert by_type["max_steps"]["passed"] is True
    assert bad["score"] < 1.0 and bad["passed"] is False


def test_scoring_step_token_cost_bounds():
    criteria = ql.validate_criteria(
        [
            {"type": "min_steps", "value": 5},
            {"type": "max_cost_usd", "value": 0.01},
            {"type": "required_tool", "value": "read_file"},
        ]
    )
    scored = ql.score_trace(_trace(_good_steps()), criteria, "code-agent", 2)
    by_type = {c["criterion"]["type"]: c for c in scored["checks"]}
    assert by_type["min_steps"]["passed"] is False  # 4 steps < 5
    assert by_type["max_cost_usd"]["passed"] is True
    assert by_type["required_tool"]["passed"] is True
    assert "4 step(s)" in by_type["min_steps"]["evidence"]


def test_score_carries_its_basis():
    scored = ql.score_trace(_trace(_good_steps()), CRITERIA, "code-agent", 3)
    assert scored["capability"] == "code-agent"
    assert scored["criteria_version"] == 3
    assert scored["trace_ref"] == "run-x"
    assert all(c["evidence"] for c in scored["checks"])
    assert all("criterion" in c and "passed" in c for c in scored["checks"])


def test_no_evidence_check_is_never_a_pass():
    empty = ql.score_trace(_trace([]), CRITERIA, "code-agent", 1)
    by_type = {c["criterion"]["type"]: c for c in empty["checks"]}
    content = by_type["expected_content"]
    assert content["passed"] is False
    assert content["no_evidence"] is True
    assert "no evidence" in content["evidence"]
    required = ql.score_trace(
        _trace([]), [{"type": "required_tool", "value": "read_file"}], "code-agent", 1
    )
    check = required["checks"][0]
    assert check["passed"] is False and check["no_evidence"] is True
    # A forbidden tool with no tool calls recorded IS evidence (the
    # empty tool list): it passes honestly, not vacuously.
    forbidden = ql.score_trace(
        _trace([]), [{"type": "forbidden_tool", "value": "execute_code"}], "code-agent", 1
    )
    assert forbidden["checks"][0]["passed"] is True
    assert "none recorded" in forbidden["checks"][0]["evidence"]


def test_low_scoring_detection():
    good = ql.score_trace(_trace(_good_steps()), CRITERIA, "code-agent", 1)
    assert ql.is_low_scoring(_trace(_good_steps()), good) is False
    bad = ql.score_trace(_trace(_bad_steps()), CRITERIA, "code-agent", 1)
    assert ql.is_low_scoring(_trace(_bad_steps(), status="error"), bad) is True
    # A run that failed but whose checks pass is still low-scoring:
    # the outcome is part of the quality signal.
    passing_failed = ql.score_trace(
        _trace(_good_steps(), status="error"), [{"type": "max_steps", "value": 10}], "code-agent", 1
    )
    assert passing_failed["passed"] is True
    assert ql.is_low_scoring(_trace(_good_steps(), status="error"), passing_failed) is True


def test_validate_criteria_rejects_bad_input():
    with pytest.raises(ValueError):
        ql.validate_criteria([])
    with pytest.raises(ValueError):
        ql.validate_criteria([{"type": "llm_judge", "value": "good?"}])
    with pytest.raises(ValueError):
        ql.validate_criteria([{"type": "max_steps", "value": -1}])
    with pytest.raises(ValueError):
        ql.validate_criteria([{"type": "expected_content", "value": "  "}])
    assert ql.validate_criteria([{"type": "max_cost_usd", "value": 1}])[0]["value"] == 1.0


# ---------------------------------------------------------------------------
# (c) Dataset entries: redaction + aggregates
# ---------------------------------------------------------------------------


def test_dataset_entry_redacts_secret_shaped_values():
    steps = [
        {"kind": "answer", "content": f"used key {SECRET} to call the API"},
        {
            "kind": "tool_call",
            "content": "call",
            "tool": "read_file",
            "tool_args": {"api_key": SECRET},
        },
    ]
    scored = ql.score_trace(_trace(steps), [{"type": "max_steps", "value": 10}], "code-agent", 1)
    entry = ql.build_dataset_entry(_trace(steps), scored)
    blob = json.dumps(entry)
    assert SECRET not in blob
    assert "***REDACTED***" in blob
    assert entry["score"] == scored["score"]
    assert entry["criteria_version"] == 1
    assert entry["trace_ref"] == "run-x"


def test_score_dataset_entries_is_reproducible():
    entries = [
        ql.build_dataset_entry(
            _trace(_good_steps(), run_id="run-1"),
            ql.score_trace(_trace(_good_steps(), run_id="run-1"), CRITERIA, "code-agent", 1),
        ),
        ql.build_dataset_entry(
            _trace(_bad_steps(), run_id="run-2", status="error"),
            ql.score_trace(
                _trace(_bad_steps(), run_id="run-2", status="error"), CRITERIA, "code-agent", 1
            ),
        ),
    ]
    first = ql.score_dataset_entries(entries, CRITERIA, "code-agent", 1)
    second = ql.score_dataset_entries(entries, CRITERIA, "code-agent", 1)
    assert first == second
    assert first["scored"] == 2
    assert first["passed"] == 1
    assert first["mean_score"] == 0.7  # (1.0 + 0.4) / 2


# ---------------------------------------------------------------------------
# (d) Compare-models (e) Improve measurement
# ---------------------------------------------------------------------------


def test_compare_models_groups_by_recorded_label_only():
    entries = [
        {"model": "mock::a", "score": 1.0, "passed": True},
        {"model": "mock::a", "score": 0.5, "passed": False},
        {"model": "mock::b", "score": 0.0, "passed": False},
        {"model": None, "score": 0.0, "passed": False},
        {"model": "  ", "score": 1.0, "passed": True},
    ]
    result = ql.compare_models(entries)
    assert result["total"] == 5
    assert result["unlabelled"] == 2
    assert result["labelled"] == 3
    by_model = {r["model"]: r for r in result["per_model"]}
    assert by_model["mock::a"]["calls"] == 2
    assert by_model["mock::a"]["mean_score"] == 0.75
    assert by_model["mock::b"]["calls"] == 1
    assert "mock::a" in {r["model"] for r in result["per_model"]}
    assert None not in {r["model"] for r in result["per_model"]}


def test_measure_improvement_records_delta_with_version():
    before = {"mean_score": 0.4, "scored": 5, "passed": 2}
    after = {"mean_score": 0.8, "scored": 5, "passed": 4}
    result = ql.measure_improvement(before, after, "low-scoring", 2, "tighten prompt")
    assert result["delta"] == 0.4
    assert result["improved"] is True
    assert result["dataset_version"] == 2
    assert result["before"] is before and result["after"] is after


# ---------------------------------------------------------------------------
# (D-P63-6) Tool cost declarations
# ---------------------------------------------------------------------------


def test_tool_definition_defaults_to_free_and_declares_safety():
    tool = ToolDefinition(name="read_file", description="read", parameters={"type": "object"})
    assert tool.cost_tier == "free"
    assert tool.safety_level == "safe"
    assert tool.read_only is True
    declared = ToolDefinition(
        name="execute_code",
        description="run",
        parameters={"type": "object"},
        cost_tier="compute",
        safety_level="destructive",
        read_only=False,
    )
    assert declared.cost_tier == "compute"
    assert declared.safety_level == "destructive"


# ---------------------------------------------------------------------------
# API (TestClient, real app + temp sqlite DB)
# ---------------------------------------------------------------------------


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def env(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    return {"client": _api_client(tmp_path, monkeypatch)}


def _auth_headers(client, username=USER):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _seed_runs():
    async def _insert(user_id: str):
        # A second account seeded directly (registration is
        # single-user via the API): its run must 404 for the
        # signed-in user, never leak. NOTE: the User row is committed
        # in its own session first — committing a new User together
        # with a child row in one flush fails FK here (the app's
        # 300+-table metadata sorts the users INSERT after the child;
        # reproduced standalone with EvalTask too, pre-existing and
        # unrelated to this batch; no production path inserts a new
        # User and a child in one session).
        from backend.models import User

        async with AsyncSessionLocal() as db:
            db.add(
                User(
                    id="other-user-id",
                    username="p363_other_user",
                    password_salt="x",
                    password_hash="x",
                )
            )
            await db.commit()
        async with AsyncSessionLocal() as db:
            db.add(
                AgentRun(
                    id="run-good",
                    user_id=user_id,
                    kind="code-agent",
                    title="Add a farewell helper",
                    model="mock::a",
                    status="done",
                    tokens=120,
                    cost_usd=0.004,
                    steps_json=json.dumps(_good_steps()),
                )
            )
            db.add(
                AgentRun(
                    id="run-bad",
                    user_id=user_id,
                    kind="code-agent",
                    title="Draft a reply",
                    model="mock::b",
                    status="error",
                    tokens=99999,
                    cost_usd=1.5,
                    steps_json=json.dumps(_bad_steps()),
                )
            )
            db.add(
                AgentRun(
                    id="run-secret",
                    user_id=user_id,
                    kind="agent",
                    title="Secret run",
                    model=None,
                    status="error",
                    tokens=10,
                    cost_usd=0.0,
                    steps_json=json.dumps(
                        [
                            {"kind": "answer", "content": f"leaked {SECRET} in the answer"},
                            {"kind": "done", "content": "done"},
                        ]
                    ),
                )
            )
            db.add(
                AgentRun(
                    id="run-running",
                    user_id=user_id,
                    kind="agent",
                    title="Still going",
                    model="mock::a",
                    status="running",
                    tokens=0,
                    cost_usd=0.0,
                    steps_json="[]",
                )
            )
            # A run owned by a different account: the API must 404 it,
            # never leak its existence. (Registration is single-user in
            # this app, so a second account cannot be registered here.)
            db.add(
                AgentRun(
                    id="run-other",
                    user_id="other-user-id",
                    kind="agent",
                    title="Someone else's run",
                    model="mock::a",
                    status="done",
                    tokens=1,
                    cost_usd=0.0,
                    steps_json=json.dumps(_good_steps()),
                )
            )
            await db.commit()

    # The user id is the registered user's id; resolve it from the DB.
    from backend.models import User

    async def _resolve():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(User).where(User.username == USER))).scalars().first()
            return row.id if row else None

    user_id = asyncio.run(_resolve())
    asyncio.run(_insert(user_id))


def _seeded(env):
    h = _auth_headers(env["client"])
    _seed_runs()
    return h


def test_api_capability_graph_from_recorded_runs(env):
    h = _seeded(env)
    r = env["client"].get("/api/quality-loop/capabilities", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["run_count"] == 4
    by_kind = {c["kind"]: c for c in body["capabilities"]}
    assert set(by_kind) == {"code-agent", "agent"}
    assert by_kind["code-agent"]["tools"] == ["execute_code", "read_file"]
    assert by_kind["code-agent"]["run_count"] == 2
    assert by_kind["agent"]["prompts"] == ["Secret run", "Still going"]
    assert body["fingerprint"]
    # Rebuild reproduces the same graph.
    again = env["client"].get("/api/quality-loop/capabilities", headers=h).json()
    assert again == body


def test_api_criteria_versioned_and_score_carries_basis(env):
    h = _seeded(env)
    r = env["client"].post(
        "/api/quality-loop/capabilities/code-agent/criteria", json={"criteria": CRITERIA}, headers=h
    )
    assert r.status_code == 201, r.text
    assert r.json()["criteria"]["version"] == 1
    r = env["client"].post(
        "/api/quality-loop/capabilities/code-agent/criteria", json={"criteria": CRITERIA}, headers=h
    )
    assert r.json()["criteria"]["version"] == 2
    got = env["client"].get("/api/quality-loop/capabilities/code-agent/criteria", headers=h).json()
    assert got["defined"] is True and got["version"] == 2
    # Unknown criteria are rejected, never stored.
    bad = env["client"].post(
        "/api/quality-loop/capabilities/code-agent/criteria",
        json={"criteria": [{"type": "llm_judge", "value": "x"}]},
        headers=h,
    )
    assert bad.status_code == 422
    # Good run: full score, basis attached.
    scored = env["client"].get("/api/quality-loop/runs/run-good/score", headers=h)
    assert scored.status_code == 200, scored.text
    body = scored.json()
    assert body["scored"] is True
    assert body["score"] == 1.0 and body["passed"] is True
    assert body["criteria_version"] == 2
    assert body["trace_ref"] == "run-good"
    assert all(c["evidence"] for c in body["checks"])
    # Bad run: low score.
    bad_score = env["client"].get("/api/quality-loop/runs/run-bad/score", headers=h).json()
    assert bad_score["score"] < 1.0 and bad_score["passed"] is False
    # Running run: no score — its trace is not final.
    running = env["client"].get("/api/quality-loop/runs/run-running/score", headers=h)
    assert running.status_code == 409
    # A capability with no criteria scores nothing, honestly.
    nocrit = env["client"].get("/api/quality-loop/runs/run-secret/score", headers=h).json()
    assert nocrit["scored"] is False
    assert "No eval criteria" in nocrit["reason"]
    # Another user's run is a 404, never a leak; a missing run too.
    assert env["client"].get("/api/quality-loop/runs/run-other/score", headers=h).status_code == 404
    assert env["client"].get("/api/quality-loop/runs/run-nope/score", headers=h).status_code == 404


def test_api_dataset_append_only_versioned_and_redacted(env):
    h = _seeded(env)
    env["client"].post(
        "/api/quality-loop/capabilities/code-agent/criteria", json={"criteria": CRITERIA}, headers=h
    )
    env["client"].post(
        "/api/quality-loop/capabilities/agent/criteria",
        json={"criteria": [{"type": "max_steps", "value": 10}]},
        headers=h,
    )
    created = env["client"].post(
        "/api/quality-loop/datasets",
        json={"name": "low-scoring", "created_from": "test"},
        headers=h,
    )
    assert created.status_code == 201, created.text
    assert created.json()["dataset"]["version"] == 1
    assert created.json()["dataset"]["entry_count"] == 0
    collected = env["client"].post(
        "/api/quality-loop/datasets/low-scoring/collect", json={}, headers=h
    )
    assert collected.status_code == 200, collected.text
    body = collected.json()
    # run-bad (failed checks) + run-secret (failed run, no model) land;
    # run-good passes and run-running is not finished.
    assert body["added"] == 2
    assert body["version"] == 2
    # Old version is immutable: still empty.
    v1 = env["client"].get("/api/quality-loop/datasets/low-scoring/versions/1", headers=h).json()
    assert v1["dataset"]["entry_count"] == 0
    v2 = env["client"].get("/api/quality-loop/datasets/low-scoring/versions/2", headers=h).json()
    assert v2["dataset"]["entry_count"] == 2
    refs = {e["trace_ref"] for e in v2["dataset"]["entries"]}
    assert refs == {"run-bad", "run-secret"}
    # The secret never reaches the dataset entry.
    assert SECRET not in json.dumps(v2["dataset"]["entries"])
    assert "***REDACTED***" in json.dumps(v2["dataset"]["entries"])
    # A second collect adds nothing and creates no new version.
    again = (
        env["client"]
        .post("/api/quality-loop/datasets/low-scoring/collect", json={}, headers=h)
        .json()
    )
    assert again["added"] == 0 and again["version"] == 2
    # Pinned-version scoring is reproducible.
    scored = env["client"].post(
        "/api/quality-loop/datasets/low-scoring/versions/2/score",
        json={"criteria": CRITERIA},
        headers=h,
    )
    assert scored.status_code == 200, scored.text
    agg = scored.json()["aggregate"]
    assert agg["scored"] == 2
    again2 = (
        env["client"]
        .post(
            "/api/quality-loop/datasets/low-scoring/versions/2/score",
            json={"criteria": CRITERIA},
            headers=h,
        )
        .json()
    )
    assert again2["aggregate"] == agg


def test_api_compare_models_excludes_unlabelled(env):
    h = _seeded(env)
    env["client"].post(
        "/api/quality-loop/capabilities/code-agent/criteria", json={"criteria": CRITERIA}, headers=h
    )
    env["client"].post(
        "/api/quality-loop/capabilities/agent/criteria",
        json={"criteria": [{"type": "max_steps", "value": 10}]},
        headers=h,
    )
    env["client"].post("/api/quality-loop/datasets", json={"name": "low-scoring"}, headers=h)
    env["client"].post("/api/quality-loop/datasets/low-scoring/collect", json={}, headers=h)
    compared = env["client"].get(
        "/api/quality-loop/compare-models?dataset=low-scoring&version=2", headers=h
    )
    assert compared.status_code == 200, compared.text
    body = compared.json()
    assert body["total"] == 2
    assert body["unlabelled"] == 1  # run-secret has no recorded model
    assert body["labelled"] == 1
    assert [r["model"] for r in body["per_model"]] == ["mock::b"]
    assert body["per_model"][0]["calls"] == 1
    # Unknown dataset version is a 404.
    missing = env["client"].get(
        "/api/quality-loop/compare-models?dataset=nope&version=1", headers=h
    )
    assert missing.status_code == 404


def test_api_measurement_before_after_on_pinned_version(env):
    h = _seeded(env)
    env["client"].post(
        "/api/quality-loop/capabilities/code-agent/criteria", json={"criteria": CRITERIA}, headers=h
    )
    env["client"].post(
        "/api/quality-loop/capabilities/agent/criteria",
        json={"criteria": [{"type": "max_steps", "value": 10}]},
        headers=h,
    )
    env["client"].post("/api/quality-loop/datasets", json={"name": "low-scoring"}, headers=h)
    env["client"].post("/api/quality-loop/datasets/low-scoring/collect", json={}, headers=h)
    strict = [{"type": "expected_content", "value": "farewell"}]
    loose = [{"type": "max_steps", "value": 10}]
    measured = env["client"].post(
        "/api/quality-loop/measurements",
        json={
            "dataset_name": "low-scoring",
            "dataset_version": 2,
            "label": "drop the content check",
            "before_criteria": strict,
            "after_criteria": loose,
        },
        headers=h,
    )
    assert measured.status_code == 201, measured.text
    body = measured.json()
    m = body["measurement"]
    assert m["dataset_name"] == "low-scoring"
    assert m["dataset_version"] == 2
    assert m["before"]["scored"] == 2 and m["after"]["scored"] == 2
    # Before: neither entry mentions "farewell" (mean 0.0). After:
    # both entries are within 10 steps (mean 1.0). Delta +1.0.
    assert m["before"]["mean_score"] == 0.0
    assert m["after"]["mean_score"] == 1.0
    assert m["delta"] == 1.0
    assert body["delta"] == 1.0
    listed = env["client"].get("/api/quality-loop/measurements", headers=h).json()
    assert len(listed["measurements"]) == 1
    assert listed["measurements"][0]["dataset_version"] == 2
    # Measuring an empty version is refused, not invented.
    env["client"].post("/api/quality-loop/datasets", json={"name": "empty-ds"}, headers=h)
    empty = env["client"].post(
        "/api/quality-loop/measurements",
        json={
            "dataset_name": "empty-ds",
            "dataset_version": 1,
            "label": "x",
            "before_criteria": strict,
            "after_criteria": loose,
        },
        headers=h,
    )
    assert empty.status_code == 409


def test_api_tool_costs_surface_tier_and_safety(env):
    h = _auth_headers(env["client"])
    r = env["client"].get("/api/quality-loop/tools/costs", headers=h)
    assert r.status_code == 200, r.text
    tools = r.json()["tools"]
    assert tools, "expected registered tools"
    for tool in tools:
        assert tool["cost_tier"] in {"free", "compute", "llm", "gpu"}
        assert tool["safety_level"] in {"safe", "caution", "destructive"}
        assert tool["name"]
