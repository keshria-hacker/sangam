"""Phase 3 P3-51 tests: per-project spec workflow, user-facing form
(reference #14 github/spec-kit, ADAPT, P1).

What P3-12 built (chain rows, converge loop, bug/idea flows) stays
covered in test_p3_12_spec_workflow.py. This file covers what P3-51
adds on top:

* the convergence report is a named, versioned artifact in the
  project (one artifact per spec, a new version per round) with a
  Converged / Not converged verdict and the failing list;
* the bug-fix flow publishes a versioned per-bug artifact in the
  project-local bugs folder (``Bugs/<bug-id> — <title>``) with the
  recorded verdict (verified / partial / failed);
* the idea assessment publishes the decided idea as a versioned
  artifact (``Ideas/<idea-id> — <title>``) carrying the go /
  needs-clarification / kill decision;
* a pipeline that was never published as a spec publishes nothing
  (chain rows still record everything).

Pattern follows test_p3_12_spec_workflow.py: fresh SQLite DB per
test, TestClient, real routes; convergence re-checks execute the
real recorded test command.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.engineering_routes  # noqa: E402,F401 — registers tables
import backend.api_routes.spec_routes  # noqa: E402,F401
import backend.api_routes.spec_workflow_routes  # noqa: E402,F401
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod
    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod
    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p351.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "p351_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _project(client, h, name="P351 project"):
    r = client.post("/api/projects", json={"name": name}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _spec_payload(test_command="true"):
    return {
        "title": "Login + export",
        "problem": "Users need to log in and export their data.",
        "goals": ["Log in with email and password", "Export data as CSV"],
        "constraints": ["No new tables"],
        "principles": ["Tests before code", "No silent failures"],
        "plan": {
            "research": "Login via the existing session scheme.",
            "data_model": "User(id, email)",
            "contracts": "POST /api/export -> CSV file download",
            "quickstart": "1. Register 2. Log in 3. GET /api/export",
        },
        "tasks": [
            {"title": "Implement login", "files": ["src/auth.py"],
             "parallel": False, "covers": ["FR-001"],
             "test_command": test_command},
            {"title": "Implement export", "files": ["src/export.py"],
             "parallel": True, "covers": ["FR-002", "FR-003"],
             "test_command": test_command},
        ],
    }


def _create_spec(client, h, project_id, test_command="true"):
    r = client.post(f"/api/projects/{project_id}/specs",
                    json=_spec_payload(test_command), headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _artifact(client, h, artifact_id):
    r = client.get(f"/api/artifacts/{artifact_id}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _artifact_text(client, h, artifact_id):
    data = _artifact(client, h, artifact_id)
    versions = data.get("versions") or []
    if versions:
        return versions[-1].get("content", "")
    return data.get("content", "") or ""


def _artifact_versions(client, h, artifact_id):
    r = client.get(f"/api/artifacts/{artifact_id}/versions", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["versions"]


def _converge(client, pid, headers=None):
    return client.post(f"/api/engineering/{pid}/chain/converge",
                       json={}, headers=headers)


def _advance_idea(client, pid, idea_id, stage, decision=None,  # noqa: PLR0917 — test helper mirrors the route payload
                  rationale="", artifact="notes", headers=None):
    body = {"stage": stage, "artifact": artifact, "rationale": rationale}
    if decision is not None:
        body["decision"] = decision
    return client.post(
        f"/api/engineering/{pid}/chain/ideas/{idea_id}/advance",
        json=body, headers=headers)


# ------------------------------------------------------- convergence report
def test_converge_publishes_named_report_artifact(client):
    h = _auth_headers(client)
    project_id = _project(client, h)
    created = _create_spec(client, h, project_id, "true")
    pid = created["pipeline_id"]

    r = _converge(client, pid, h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "converged"
    assert body["rounds"][0]["report_artifact_id"]

    specs = client.get(f"/api/projects/{project_id}/specs",
                       headers=h).json()
    assert len(specs) == 1
    titles = [a["title"] for a in specs[0]["artifacts"]]
    assert "Spec: Login + export — converge-report" in titles
    assert specs[0]["state"]["convergence"] == "converged"

    report_id = body["rounds"][0]["report_artifact_id"]
    text = _artifact_text(client, h, report_id)
    assert "- Status: Converged" in text
    assert "Failing tasks: none" in text

    # A second run versions the same artifact instead of creating a
    # second report artifact (the loop returns "converged" as soon as
    # a round converges, so the second run is one more round).
    r2 = _converge(client, pid, h)
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "converged"
    assert r2.json()["rounds"][0]["report_artifact_id"] == report_id
    assert len(_artifact_versions(client, h, report_id)) == 2
    specs2 = client.get(f"/api/projects/{project_id}/specs",
                        headers=h).json()
    reports = [a for a in specs2[0]["artifacts"]
               if a["stage"] == "converge-report"]
    assert len(reports) == 1


def test_converge_not_converged_report_lists_failures(client):
    h = _auth_headers(client)
    project_id = _project(client, h)
    created = _create_spec(client, h, project_id, "false")
    pid = created["pipeline_id"]

    r = _converge(client, pid, h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "stalled"  # same failing signature twice
    assert body["rounds"][0]["converged"] is False
    assert body["rounds"][0]["failing_tasks"] == ["T1", "T2"]

    report_id = body["rounds"][0]["report_artifact_id"]
    assert report_id
    text = _artifact_text(client, h, report_id)
    assert "- Status: Not converged" in text
    assert "Failing tasks: T1, T2" in text

    latest = client.get(f"/api/engineering/{pid}/chain/converge").json()
    assert latest["status"] == "not-converged"
    assert "- Status: Not converged" in latest["report"]


# ------------------------------------------------------------ bug artifacts
def _bug_flow(client, h, pid, verdict, fix_command="true"):
    r = client.post(f"/api/engineering/{pid}/chain/bugs",
                    json={"title": "Crash on save", "symptoms": "boom",
                          "reproduction": "click save"}, headers=h)
    assert r.status_code == 201, r.text
    bug_id = r.json()["id"]
    assert r.json()["artifact_id"]
    artifact_id = r.json()["artifact_id"]

    r = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug_id}/fix",
        json={"test_command": fix_command, "note": "patched save"},
        headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["artifact_id"] == artifact_id

    r = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug_id}/verify",
        json={"verdict": verdict, "evidence": "ran the suite"},
        headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["artifact_id"] == artifact_id
    return bug_id, artifact_id


def test_bug_flow_publishes_versioned_per_bug_artifacts(client):
    h = _auth_headers(client)
    project_id = _project(client, h)
    pid = _create_spec(client, h, project_id)["pipeline_id"]

    bug_id, artifact_id = _bug_flow(client, h, pid, "partial")
    art = _artifact(client, h, artifact_id)
    assert art["title"] == f"Bugs/{bug_id} — Crash on save"
    assert art["type"] == "spec"
    text = _artifact_text(client, h, artifact_id)
    assert f"Bug: {bug_id}" in text
    assert "Verdict: partial" in text
    assert "- Fix 1: `true` → passed" in text
    # create (v1) + fix (v2) + verify (v3) on the same artifact.
    assert len(_artifact_versions(client, h, artifact_id)) == 3

    bugs = client.get(f"/api/engineering/{pid}/chain/bugs").json()
    assert len(bugs) == 1
    assert bugs[0]["verdict"] == "partial"
    assert bugs[0]["artifact_id"] == artifact_id

    # A second bug gets its own artifact in the bugs folder.
    bug2, art2 = _bug_flow(client, h, pid, "failed", fix_command="false")
    assert art2 != artifact_id
    assert _artifact(client, h, art2)["title"].startswith(f"Bugs/{bug2} — ")
    assert "Verdict: failed" in _artifact_text(client, h, art2)
    assert "- Fix 1: `false` → failed" in _artifact_text(client, h, art2)

    # And a verified verdict records as verified, not partial/failed.
    bug3, art3 = _bug_flow(client, h, pid, "verified")
    assert "Verdict: verified" in _artifact_text(client, h, art3)


# ----------------------------------------------------------- idea artifacts
def test_idea_decide_publishes_decision_artifact(client):
    h = _auth_headers(client)
    project_id = _project(client, h)
    pid = _create_spec(client, h, project_id)["pipeline_id"]

    r = client.post(f"/api/engineering/{pid}/chain/ideas",
                    json={"title": "Dark mode", "problem": "Too bright"},
                    headers=h)
    assert r.status_code == 201, r.text
    idea_id = r.json()["id"]

    # Pre-decide stages publish nothing: the decision record is the
    # artifact (D-P51-4, keep it minimal).
    for stage in ("research", "define", "shape"):
        r = _advance_idea(client, pid, idea_id, stage, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["artifact_id"] is None

    r = _advance_idea(client, pid, idea_id, "decide", decision="kill", headers=h,
                      rationale="No demand", artifact="Ship it")
    assert r.status_code == 200, r.text
    artifact_id = r.json()["artifact_id"]
    assert artifact_id
    art = _artifact(client, h, artifact_id)
    assert art["title"] == f"Ideas/{idea_id} — Dark mode"
    text = _artifact_text(client, h, artifact_id)
    assert "Decision: kill" in text
    assert "No demand" in text

    ideas = client.get(f"/api/engineering/{pid}/chain/ideas").json()
    assert len(ideas) == 1
    assert ideas[0]["decision"] == "kill"
    assert ideas[0]["artifact_id"] == artifact_id

    # go and needs-clarification decide the same way.
    for decision in ("go", "needs-clarification"):
        r = client.post(f"/api/engineering/{pid}/chain/ideas",
                        json={"title": f"Idea {decision}",
                              "problem": "p"}, headers=h)
        iid = r.json()["id"]
        for stage in ("research", "define", "shape"):
            assert _advance_idea(client, pid, iid, stage,
                                 headers=h).status_code == 200
        r = _advance_idea(client, pid, iid, "decide", decision=decision,
                          rationale="r", artifact="a", headers=h)
        assert r.status_code == 200, r.text
        aid = r.json()["artifact_id"]
        assert aid
        assert f"Decision: {decision}" in _artifact_text(client, h, aid)


# ------------------------------------------- unpublished pipeline publishes
def test_unpublished_pipeline_publishes_nothing(client):
    h = _auth_headers(client)
    r = client.post("/api/engineering",
                    json={"title": "Direct pipeline", "goal": "g"},
                    headers=h)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]

    r = client.post(f"/api/engineering/{pid}/chain/bugs",
                    json={"title": "Orphan bug", "symptoms": "x"},
                    headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["artifact_id"] is None
    # The chain row still records the bug.
    bugs = client.get(f"/api/engineering/{pid}/chain/bugs").json()
    assert len(bugs) == 1
    assert bugs[0]["artifact_id"] is None
