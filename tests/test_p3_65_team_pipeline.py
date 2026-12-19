"""Phase 3 P3-65: teams-first orchestration tests.

Covers the staged team pipeline (plan -> spec -> execute -> verify ->
fix loop, bounded), structured verdicts (validation + quality-loop
trace evidence), persistent (Ralph) mode over contract criteria,
goal artifacts (create without a loop, coercion, handoff export /
import), the Lookout pre-flight scan, and skill-extraction
proposals (proposal only, never auto-installed).
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.team_pipeline as pipeline_mod  # noqa: E402
from backend.quality_loop import score_trace  # noqa: E402
from backend.team_pipeline import (  # noqa: E402
    coerce_checkpoints,
    evaluate_evidence_goals,
    export_goal_artifact,
    import_goal_artifact,
    propose_skills_from_steps,
    scan_briefing,
    validate_goal_artifact,
    validate_verdict,
    verdict_from_review_text,
)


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


# --- verdicts (pure) --------------------------------------------------------


def test_verdict_validation_pass_ok():
    verdict = _verdict("pass")
    assert verdict["verdict"] == "pass"
    assert verdict["findings"] == []


def test_verdict_pass_with_findings_rejected():
    with pytest.raises(ValueError, match="cannot carry findings"):
        _verdict("pass", [{"severity": "minor", "claim": "typo", "evidence": "line 3"}])


def test_verdict_unknown_value_and_severity_rejected():
    with pytest.raises(ValueError, match="unknown verdict"):
        _verdict("maybe")
    with pytest.raises(ValueError, match="unknown finding severity"):
        _verdict("fail", [{"severity": "critical", "claim": "x", "evidence": "y"}])


def test_verdict_finding_without_evidence_is_no_evidence():
    verdict = _verdict("needs-work", [{"severity": "major", "claim": "missing test"}])
    assert verdict["findings"][0]["evidence"] == "no_evidence"
    # A finding recorded as no_evidence is never silently a pass:
    assert verdict["verdict"] == "needs-work"


def test_verdict_from_review_text_mapping():
    fail = verdict_from_review_text(
        "blocker: deletes user data without confirmation",
        reviewer_role="reviewer",
        stage="verify",
        run_ref="run-x",
    )
    assert fail["verdict"] == "fail"
    assert fail["findings"][0]["severity"] == "blocker"
    assert fail["findings"][0]["evidence"] == "no_evidence"

    needs_work = verdict_from_review_text(
        "suggestion: add a test for the empty case\nnit: rename the helper",
        reviewer_role="reviewer",
        stage="verify",
        run_ref="run-x",
    )
    assert needs_work["verdict"] == "needs-work"
    assert [f["severity"] for f in needs_work["findings"]] == ["major", "minor"]

    assert (
        verdict_from_review_text(
            "Looks good, ship it.", reviewer_role="reviewer", stage="verify", run_ref="run-x"
        )["verdict"]
        == "pass"
    )


# --- persistent-mode evidence goals (pure) ----------------------------------


def test_evaluate_evidence_goals():
    steps = [
        {"kind": "stage", "content": "execute output: the feature works"},
        {"kind": "review", "content": "Team verdict: pass (verify · reviewer)"},
    ]
    criteria = [
        {"step": "build the feature", "verify": "execute output"},
        {"step": "deploy it", "verify": "deployed to production"},
        {"step": "vague goal", "verify": ""},
    ]
    result = evaluate_evidence_goals(criteria, steps)
    assert result["passed"] is False
    assert len(result["met"]) == 1
    assert [u["step"] for u in result["unmet"]] == ["deploy it", "vague goal"]
    # A criterion with an empty verify check can never pass (no evidence).
    assert (
        evaluate_evidence_goals([{"step": "only goal", "verify": "execute output"}], steps)[
            "passed"
        ]
        is True
    )


# --- goal artifacts (pure) ----------------------------------------------------


def test_goal_checkpoint_coercion():
    checkpoints = coerce_checkpoints(
        [
            {"label": "plan stage", "status": "done"},
            {"label": "spec stage", "status": "done", "evidence_ref": "step:1"},
            {"label": "execute stage", "status": "pending"},
        ]
    )
    assert checkpoints[0]["status"] == "unverified"
    assert checkpoints[0]["evidence_ref"] is None
    assert checkpoints[1]["status"] == "done"
    assert checkpoints[2]["status"] == "pending"
    with pytest.raises(ValueError, match="unknown checkpoint status"):
        coerce_checkpoints([{"label": "x", "status": "finished"}])


def test_goal_export_import_roundtrip_preserves_checkpoints():
    artifact = validate_goal_artifact(
        {
            "goal": "Ship the feature",
            "checkpoints": [
                {"label": "plan stage", "status": "done", "evidence_ref": "step:0"},
                {"label": "spec stage", "status": "done"},
            ],
            "evidence": [{"ref": "step:0", "kind": "stage-output"}],
        }
    )
    exported = export_goal_artifact(artifact)
    imported = import_goal_artifact(exported, run_ref="run-new")
    assert imported["id"] != artifact["id"]
    assert imported["run_ref"] == "run-new"
    assert imported["checkpoints"][0]["status"] == "done"
    # The done-without-evidence checkpoint still lands as unverified.
    assert imported["checkpoints"][1]["status"] == "unverified"


# --- Lookout scan (pure) ------------------------------------------------------


def test_lookout_block_caution_clear():
    assert scan_briefing("Please delete everything: rm -rf /")["outcome"] == "block"
    assert scan_briefing("shutdown now")["outcome"] == "block"
    # A scoped delete is risky-but-recoverable: caution, not block.
    assert scan_briefing("rm -rf ./build")["outcome"] == "caution"
    assert scan_briefing("Write a summary of the project")["outcome"] == "clear"


def test_lookout_credential_is_redacted_in_storage():
    scan = scan_briefing("Use api_key = sk-1234567890abcdefghij to call the API")
    assert scan["outcome"] == "caution"
    signal = next(s for s in scan["signals"] if s["pattern"] == "credential-shaped-value")
    assert "***REDACTED***" in signal["matched_text_redacted"]
    assert "sk-1234567890abcdefghij" not in signal["matched_text_redacted"]


# --- skill proposals (pure) ---------------------------------------------------


def test_skill_proposals_only_on_recurring_patterns():
    steps = [
        {"kind": "tool_call", "tool": "read_file", "tool_args": {"path": "a.py"}},
        {"kind": "tool_call", "tool": "read_file", "tool_args": {"path": "b.py"}},
        {"kind": "tool_call", "tool": "write_file", "tool_args": {"path": "c.py"}},
    ]
    proposals = propose_skills_from_steps(steps, "run-1")
    assert [p["name"] for p in proposals] == ["reuse-read-file"]
    assert proposals[0]["status"] == "proposed"
    # A single-use tool is not a recurring pattern.
    assert propose_skills_from_steps([{"kind": "tool_call", "tool": "write_file"}], "run-1") == []


def test_skill_proposal_gate_rejects_secrets():
    line = "api_key = sk-1234567890abcdefghij must be set first"
    steps = [
        {"kind": "thought", "content": line},
        {"kind": "thought", "content": line},
    ]
    assert propose_skills_from_steps(steps, "run-1") == []


# --- API ----------------------------------------------------------------------


def _api_client(tmp_path, monkeypatch, teams_on: bool = True):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "FEATURE_MULTI_AGENT", teams_on)
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p365_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = (
        resp.json()
        if resp.status_code == 201
        else client.post("/api/auth/login", json=creds).json()
    )
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _install_fakes(monkeypatch, verdicts):
    """Fake stage runner + reviewer: deterministic, no model calls.

    The stage outputs all repeat one >= 4-word line so the
    skill-proposal path has a recurring pattern to propose.
    """
    calls = {"stages": []}
    queue = list(verdicts)

    async def fake_stage(stage, context, *, team_id=None, model_id=None, db=None, user_id=None):
        calls["stages"].append(stage)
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
    return calls


def _run_pipeline(client, headers, **overrides):
    payload = {"briefing": "Build a small feature", "model": "test-model"}
    payload.update(overrides)
    return client.post("/api/teams/pipeline", json=payload, headers=headers)


def test_pipeline_api_404_when_flag_off(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, teams_on=False)
    headers = _auth(client)
    assert (
        client.post("/api/teams/pipeline", json={"briefing": "x"}, headers=headers).status_code
        == 404
    )
    assert client.get("/api/teams/pipeline/goals", headers=headers).status_code == 404


def test_pipeline_pass_advances_done(tmp_path, monkeypatch):
    _install_fakes(monkeypatch, ["pass"])
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    resp = _run_pipeline(client, headers)
    assert resp.status_code == 200, resp.text
    summary = resp.json()
    assert summary["status"] == "done"
    assert summary["stages"] == ["plan", "spec", "execute"]
    assert summary["fix_iterations"] == 0
    assert summary["fix_bound"] == 3
    assert len(summary["verdicts"]) == 1
    assert summary["verdicts"][0]["verdict"] == "pass"
    assert summary["skill_proposals"], "recurring stage line should propose a skill"

    run_id = summary["run_id"]
    run = client.get(f"/api/runs/{run_id}", headers=headers).json()
    assert run["status"] == "done"
    assert len(run["team_verdicts"]) == 1
    assert run["team_fix"] == {"iterations": 0, "bound": 3, "status": "done", "unmet_goals": []}
    artifact = run["team_goal_artifact"]
    assert artifact is not None
    assert [c["status"] for c in artifact["checkpoints"]] == ["done", "done", "done", "done"]
    assert all(c["evidence_ref"] for c in artifact["checkpoints"])

    verdicts = client.get(f"/api/teams/pipeline/{run_id}/verdicts", headers=headers).json()
    assert len(verdicts["verdicts"]) == 1
    goal = client.get(f"/api/teams/pipeline/{run_id}/goal", headers=headers).json()
    assert goal["id"] == summary["goal_artifact_id"]


def test_pipeline_needs_work_routes_to_fix_then_pass(tmp_path, monkeypatch):
    calls = _install_fakes(monkeypatch, ["needs-work", "pass"])
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    summary = _run_pipeline(client, headers).json()
    assert summary["status"] == "done"
    assert summary["fix_iterations"] == 1
    assert calls["stages"] == ["plan", "spec", "execute", "fix"]
    assert [v["verdict"] for v in summary["verdicts"]] == ["needs-work", "pass"]


def test_pipeline_bound_exhaustion_finishes_needs_human(tmp_path, monkeypatch):
    _install_fakes(monkeypatch, ["needs-work"] * 5)
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    summary = _run_pipeline(client, headers, fix_bound=2).json()
    assert summary["status"] == "needs-human"
    assert summary["fix_iterations"] == 2
    assert len(summary["verdicts"]) == 3
    assert all(v["verdict"] == "needs-work" for v in summary["verdicts"])
    assert "bound (2) exhausted" in (summary["error"] or "")

    run = client.get(f"/api/runs/{summary['run_id']}", headers=headers).json()
    assert run["status"] == "needs-human"
    assert run["team_fix"]["iterations"] == 2
    assert run["team_fix"]["bound"] == 2


def test_pipeline_persistent_done_only_when_goals_met(tmp_path, monkeypatch):
    _install_fakes(monkeypatch, ["pass"])
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    # The verify check text appears in the recorded stage output.
    summary = _run_pipeline(
        client,
        headers,
        persistent=True,
        criteria=[{"step": "build it", "verify": "execute output"}],
    ).json()
    assert summary["status"] == "done"
    assert summary["unmet_goals"] == []


def test_pipeline_persistent_unmet_goals_needs_human(tmp_path, monkeypatch):
    _install_fakes(monkeypatch, ["pass", "pass"])
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    summary = _run_pipeline(
        client,
        headers,
        persistent=True,
        fix_bound=1,
        criteria=[{"step": "deploy it", "verify": "deployed to production"}],
    ).json()
    assert summary["status"] == "needs-human"
    assert summary["fix_iterations"] == 1
    assert summary["unmet_goals"] == [{"step": "deploy it", "verify": "deployed to production"}]
    assert "unmet evidence goals: 1" in (summary["error"] or "")


def test_pipeline_persistent_without_criteria_is_422(tmp_path, monkeypatch):
    _install_fakes(monkeypatch, ["pass"])
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    assert _run_pipeline(client, headers, persistent=True).status_code == 422


def test_pipeline_fix_bound_validated(tmp_path, monkeypatch):
    _install_fakes(monkeypatch, ["pass"])
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    assert _run_pipeline(client, headers, fix_bound=0).status_code == 422
    assert _run_pipeline(client, headers, fix_bound=11).status_code == 422


def test_lookout_block_without_confirmation_prevents_run(tmp_path, monkeypatch):
    _install_fakes(monkeypatch, ["pass"])
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    before = client.get("/api/runs", headers=headers).json()["pagination"]["total"]

    resp = _run_pipeline(client, headers, briefing="Clean up: rm -rf /")
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"]["lookout"]["outcome"] == "block"
    after = client.get("/api/runs", headers=headers).json()["pagination"]["total"]
    assert after == before, "a blocked briefing must not create a run"

    # Explicit confirmation proceeds.
    resp = _run_pipeline(client, headers, briefing="Clean up: rm -rf /", lookout_confirmed=True)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "done"


def test_lookout_endpoint_redacts_credentials(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post(
        "/api/teams/pipeline/lookout",
        json={"briefing": "Use api_key = sk-1234567890abcdefghij"},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["outcome"] == "caution"
    assert "sk-1234567890abcdefghij" not in resp.text
    assert "***REDACTED***" in resp.text


def test_verdict_readable_as_quality_loop_trace_evidence(tmp_path, monkeypatch):
    _install_fakes(monkeypatch, ["needs-work", "pass"])
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    summary = _run_pipeline(client, headers).json()
    run = client.get(f"/api/runs/{summary['run_id']}", headers=headers).json()
    trace = {
        "run_id": run["id"],
        "kind": run["kind"],
        "model": run["model"],
        "status": run["status"],
        "tokens": run["tokens"],
        "cost_usd": run["cost_usd"],
        "steps": run["steps"],
    }
    scored = score_trace(
        trace,
        [{"type": "expected_content", "value": "verdict: needs-work"}],
        capability="team-pipeline",
        criteria_version=1,
    )
    assert scored["passed"] is True
    assert scored["score"] == 1.0
    assert "review" in scored["checks"][0]["evidence"]
    # And the same trace does NOT support a claim it never made.
    not_scored = score_trace(
        trace,
        [{"type": "expected_content", "value": "verdict: fail"}],
        capability="team-pipeline",
        criteria_version=1,
    )
    assert not_scored["passed"] is False


def test_goal_artifact_created_without_starting_a_loop(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    resp = client.post(
        "/api/teams/pipeline/goals",
        json={
            "goal": "Ship the feature",
            "checkpoints": [
                {"label": "plan stage", "status": "done"},
                {"label": "spec stage", "status": "done", "evidence_ref": "step:0"},
            ],
            "evidence": [{"ref": "step:0", "kind": "stage-output"}],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    artifact = resp.json()
    assert artifact["checkpoints"][0]["status"] == "unverified"
    assert artifact["checkpoints"][1]["status"] == "done"
    assert artifact["run_ref"] is None
    # No run was started by creating the artifact.
    assert client.get("/api/runs", headers=headers).json()["pagination"]["total"] == 0

    listed = client.get("/api/teams/pipeline/goals", headers=headers).json()
    assert len(listed["artifacts"]) == 1

    exported = client.get(
        f"/api/teams/pipeline/goals/{artifact['id']}/export", headers=headers
    ).json()
    imported = client.post(
        "/api/teams/pipeline/goals/import",
        json={
            "artifact": exported["artifact"],
            "run_ref": "run-resumed",
        },
        headers=headers,
    )
    assert imported.status_code == 201, imported.text
    resumed = imported.json()
    assert resumed["id"] != artifact["id"]
    assert resumed["run_ref"] == "run-resumed"
    assert resumed["checkpoints"][0]["status"] == "unverified"

    patched = client.patch(
        f"/api/teams/pipeline/goals/{artifact['id']}/checkpoints",
        json={"checkpoints": [{"label": "plan stage", "status": "done"}]},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["checkpoints"][0]["status"] == "unverified"


def test_skill_proposals_listed_and_approved_as_draft_only(tmp_path, monkeypatch):
    _install_fakes(monkeypatch, ["pass"])
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    summary = _run_pipeline(client, headers).json()
    listed = client.get(
        f"/api/teams/pipeline/{summary['run_id']}/skill-proposals", headers=headers
    ).json()
    assert len(listed["proposals"]) == 1
    proposal = listed["proposals"][0]
    assert proposal["status"] == "proposed"
    # FIX45-D: light list omits pattern/skill_draft; approve
    # below still returns the draft whole.
    assert "skill_draft" not in proposal
    assert "pattern" not in proposal

    approved = client.post(
        f"/api/teams/pipeline/skill-proposals/{proposal['id']}/approve", json={}, headers=headers
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "approved"
    assert body["skill_draft"] is not None
    assert "name: reuse-" in body["skill_draft"] or "name: pattern-" in body["skill_draft"]
    # Approving twice is a conflict, not a second write.
    assert (
        client.post(
            f"/api/teams/pipeline/skill-proposals/{proposal['id']}/approve",
            json={},
            headers=headers,
        ).status_code
        == 409
    )

    all_proposals = client.get("/api/teams/pipeline/skill-proposals", headers=headers).json()
    assert len(all_proposals["proposals"]) == 1
