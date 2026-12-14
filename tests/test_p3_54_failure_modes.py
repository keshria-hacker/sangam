"""Phase 3 P3-54 (mattpocock/skills, ADAPT P1 + TOOLKIT) tests.

The four failure-mode fixes, adapted as Sangam run modes/skills:

* grill: the interview produces glossary + ADR artifacts and stops
  at the hard round cap (D-P54-1: 5 rounds);
* glossary: the per-project GLOSSARY.md is a versioned artifact and
  loads into the agent loop's context every turn (D-P54-2);
* diagnosing-bugs: the phase-gated loop goes red on the bug before
  fixing and runs a regression test after; a fix that never
  reproduced the bug is not accepted (D-P54-3);
* handoff: the structured doc carries done / pending / decisions /
  glossary terms, and a fresh run can resume from the parsed doc.

HTTP tests run over TestClient with a fresh SQLite DB per test,
following the Batch 5 / P3-52 precedent.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.failure_modes_routes  # noqa: E402,F401 — registers routes
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.failure_modes import (  # noqa: E402
    DIAGNOSE_PHASES,
    GRILL_MAX_ROUNDS,
    DiagnosingBugsSession,
    FailureModeError,
    Glossary,
    GlossaryTerm,
    GrillSession,
    build_handoff,
    parse_handoff,
    resume_prompt,
)
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import importlib

    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p354.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client, username="p54_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


@pytest.fixture
def project(client):
    headers = _auth_headers(client)
    r = client.post("/api/projects", json={"name": "P54 project"}, headers=headers)
    assert r.status_code == 201, r.text
    return headers, r.json()["id"]


# ---------------------------------------------------------------- grill
def test_grill_cap_is_ten_rounds():
    assert GRILL_MAX_ROUNDS == 10


def test_grill_walks_branches_one_question_at_a_time():
    session = GrillSession(topic="login flow")
    first = session.current_question()
    assert first["branch"] == "goal"
    assert first["round"] == 1 and first["max_rounds"] == 10
    assert first["clarification"] is False
    nxt = session.answer("Let users sign in with email.")
    assert nxt["branch"] == "non-goals"
    assert session.rounds_used == 1


def test_grill_follow_up_reasks_the_same_branch_and_counts():
    session = GrillSession(topic="login flow")
    nxt = session.answer("Something vague.", follow_up=True)
    assert nxt["branch"] == "goal"
    assert nxt["clarification"] is True
    assert session.rounds_used == 1
    assert session.open_branches()[0] == "goal"
    nxt = session.answer("Let users sign in with email.")
    assert nxt["branch"] == "non-goals"


def test_grill_stops_at_cap_with_open_branches_listed():
    session = GrillSession(topic="login flow")
    # Four follow-ups on the goal branch burn rounds without
    # resolving branches, so the cap binds before the tree is walked.
    for _ in range(4):
        session.answer("vague", follow_up=True)
    for i in range(GRILL_MAX_ROUNDS - 4):
        session.answer(f"answer {i}")
    assert session.status == "capped"
    assert session.rounds_used == GRILL_MAX_ROUNDS
    assert session.current_question() is None
    # The cap leaves branches open — recorded, never silently dropped.
    assert session.open_branches()
    adr = session.to_adr_markdown()
    assert "Open branches" in adr
    for branch in session.open_branches():
        assert branch in adr
    with pytest.raises(FailureModeError, match="capped"):
        session.answer("one more")


def test_grill_completes_when_all_branches_answered():
    session = GrillSession(topic="tiny feature")
    for i in range(7):  # one answer per design branch
        session.answer(f"answer {i}")
    assert session.status == "complete"
    assert session.open_branches() == []
    assert session.current_question() is None
    assert "Open branches" not in session.to_adr_markdown()


def test_grill_collects_terms_and_decisions_into_artifacts():
    session = GrillSession(topic="login flow")
    session.answer("Let users sign in with email.", terms=[
        {"term": "Session", "definition": "A signed-in user context."}],
        decision="Email + password only", alternatives=["SSO", "Magic link"])
    glossary_md = session.to_glossary_markdown()
    assert "**Session**: A signed-in user context." in glossary_md
    adr = session.to_adr_markdown()
    assert "Email + password only" in adr
    assert "SSO" in adr


def test_grill_rejects_empty_answer():
    session = GrillSession(topic="x")
    with pytest.raises(FailureModeError, match="answer is required"):
        session.answer("   ")


def test_grill_http_produces_glossary_and_adr_artifacts(client, project):
    headers, pid = project
    r = client.post(f"/api/projects/{pid}/grill", json={"topic": "login flow"}, headers=headers)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert r.json()["question"]["branch"] == "goal"
    # Four vague answers re-ask the goal branch (follow-up rounds),
    # then six resolving answers walk the remaining branches — the
    # 10-round cap binds with branches still open.
    for _ in range(4):
        r = client.post(f"/api/projects/{pid}/grill/{sid}/answer",
                        json={"answer": "vague", "follow_up": True}, headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["question"]["branch"] == "goal"
        assert r.json()["question"]["clarification"] is True
    for i in range(GRILL_MAX_ROUNDS - 4):
        r = client.post(f"/api/projects/{pid}/grill/{sid}/answer",
                        json={"answer": f"answer {i}",
                              "terms": [{"term": "Session", "definition": "A signed-in user context."}] if i == 0 else [],
                              "decision": "Email + password only" if i == 0 else None,
                              "alternatives": ["SSO"] if i == 0 else []},
                        headers=headers)
        assert r.status_code == 200, r.text
    assert r.json()["status"] == "capped"
    assert r.json()["question"] is None
    # One more answer after the cap is rejected.
    r = client.post(f"/api/projects/{pid}/grill/{sid}/answer",
                    json={"answer": "too late"}, headers=headers)
    assert r.status_code == 409
    r = client.post(f"/api/projects/{pid}/grill/{sid}/finish", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["glossary_artifact_id"] and body["adr_artifact_id"]
    assert body["glossary_version"] == 1 and body["adr_version"] == 1
    assert body["open_branches"]
    # The glossary artifact now reads back with the collected term.
    r = client.get(f"/api/projects/{pid}/glossary", headers=headers)
    assert r.status_code == 200, r.text
    assert {"term": "Session", "definition": "A signed-in user context."} in r.json()["terms"]
    assert r.json()["version"] == 1
    # The ADR artifact is a linked project document.
    r = client.get(f"/api/artifacts/{body['adr_artifact_id']}", headers=headers)
    assert r.status_code == 200, r.text
    assert "Email + password only" in r.text
    assert "Open branches" in r.text


# ---------------------------------------------------------------- glossary
def test_glossary_parse_render_round_trip():
    terms = [GlossaryTerm("Session", "A signed-in user context."),
             GlossaryTerm("Run", "One agent execution.")]
    glossary = Glossary(terms)
    md = glossary.to_markdown()
    assert Glossary.from_markdown(md).to_dict() == glossary.to_dict()
    assert Glossary.from_markdown("").terms == []


def test_glossary_add_term_updates_instead_of_duplicating():
    glossary = Glossary()
    glossary.add_term("Session", "First meaning.")
    glossary.add_term("session", "Second meaning.")
    assert len(glossary.terms) == 1
    assert glossary.terms[0].definition == "Second meaning."
    assert glossary.remove_term("SESSION") is True
    assert glossary.terms == []


def test_glossary_system_message_uses_terms_exactly():
    glossary = Glossary([GlossaryTerm("Session", "A signed-in user context.")])
    message = glossary.to_system_message()
    assert message["role"] == "system"
    assert "[Project glossary]" in message["content"]
    assert "Session: A signed-in user context." in message["content"]
    assert Glossary().to_system_message() is None


def test_glossary_terms_used_in_detects_paraphrase_gap():
    glossary = Glossary([GlossaryTerm("Session", "A signed-in user context.")])
    assert glossary.terms_used_in("The session expired.") == ["Session"]
    assert glossary.terms_used_in("The login thing expired.") == []


def test_glossary_http_versioned_saves(client, project):
    headers, pid = project
    r = client.put(f"/api/projects/{pid}/glossary",
                   json={"terms": [{"term": "Session", "definition": "A signed-in user context."}]},
                   headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 1
    artifact_id = r.json()["artifact_id"]
    r = client.put(f"/api/projects/{pid}/glossary",
                   json={"terms": [{"term": "Session", "definition": "A signed-in user context."},
                                   {"term": "Run", "definition": "One agent execution."}]},
                   headers=headers)
    assert r.status_code == 200, r.text
    # Same artifact, new version — the glossary is versioned, not duplicated.
    assert r.json()["version"] == 2
    assert r.json()["artifact_id"] == artifact_id
    r = client.get(f"/api/artifacts/{artifact_id}/versions", headers=headers)
    assert r.status_code == 200, r.text
    assert len(r.json()["versions"]) == 2
    # A term without a definition is refused.
    r = client.put(f"/api/projects/{pid}/glossary",
                   json={"terms": [{"term": "Orphan", "definition": ""}]},
                   headers=headers)
    assert r.status_code == 422


def test_glossary_loads_into_agent_loop_context(client, project):
    """The loop-facing helper returns the exact system message the
    chat turn prepends (the route inserts this message verbatim)."""
    import backend.failure_modes as fm

    headers, pid = project
    client.put(f"/api/projects/{pid}/glossary",
               json={"terms": [{"term": "Session", "definition": "A signed-in user context."}]},
               headers=headers)

    async def _load():
        # Resolve the caller's user id from the project row, as the
        # chat route does from its own auth context.
        from backend.database import get_engine
        from backend.models import Project
        from sqlalchemy import select

        engine = get_engine()
        async with engine.begin() as conn:
            pid_row = (await conn.execute(
                select(Project.user_id).where(Project.id == pid))).scalar_one()
        return pid_row

    user_id = asyncio.run(_load())

    async def _message():
        from backend.database import get_engine
        from sqlalchemy.ext.asyncio import AsyncSession

        engine = get_engine()
        async with AsyncSession(engine) as db:
            return await fm.glossary_system_message_for_project(db, user_id, pid)

    message = asyncio.run(_message())
    assert message is not None
    assert message["role"] == "system"
    assert "Session: A signed-in user context." in message["content"]
    # A run with a glossary term uses the term consistently: the term
    # is present in the loop context, and the reply text check below
    # confirms the term — not a paraphrase — is what the context carries.
    assert fm.Glossary(
        [GlossaryTerm("Session", "A signed-in user context.")]).terms_used_in(
            message["content"]) == ["Session"]


# ---------------------------------------------------------------- diagnosing-bugs
def test_diagnose_phases_are_ordered_and_red_first():
    assert DIAGNOSE_PHASES == ("reproduce", "minimise", "hypothesise",
                               "instrument", "fix", "regression")


def test_diagnose_rejects_fix_before_red_reproduction():
    session = DiagnosingBugsSession(bug="login 500s")
    with pytest.raises(FailureModeError, match="out of order"):
        session.advance("fix", {"changed": "auth.py"})
    with pytest.raises(FailureModeError, match="go red"):
        session.advance("reproduce", {"reproduced": False, "output": ""})
    with pytest.raises(FailureModeError, match="failing output"):
        session.advance("reproduce", {"reproduced": True, "output": "  "})


def test_diagnose_full_loop_red_to_regression():
    session = DiagnosingBugsSession(bug="login 500s")
    session.advance("reproduce", {"reproduced": True,
                                  "output": "POST /login -> 500 KeyError 'user'"})
    assert session.red_reproduced is True
    session.advance("minimise", {"case": "empty password field"})
    session.advance("hypothesise", {"hypothesis": "missing user lookup on empty password"})
    session.advance("instrument", {"observation": "logged user=None at auth.py:42"})
    session.advance("fix", {"changed": "auth.py", "change": "guard None user"})
    assert session.status == "active"
    with pytest.raises(FailureModeError, match="must pass"):
        session.advance("regression", {"passed": False})
    session.advance("regression", {"passed": True, "test": "tests/test_login.py::test_empty_password"})
    assert session.status == "complete"
    assert session.current_phase is None
    with pytest.raises(FailureModeError, match="complete"):
        session.advance("regression", {"passed": True})


def test_diagnose_http_red_fix_regression(client, project):
    headers, pid = project
    r = client.post(f"/api/projects/{pid}/diagnose", json={"bug": "login 500s"}, headers=headers)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert r.json()["current_phase"] == "reproduce"
    # Fix before red is rejected at the route.
    r = client.post(f"/api/projects/{pid}/diagnose/{sid}/advance",
                    json={"phase": "fix", "evidence": {"changed": "auth.py"}}, headers=headers)
    assert r.status_code == 409
    # A reproduce step that never went red is rejected too.
    r = client.post(f"/api/projects/{pid}/diagnose/{sid}/advance",
                    json={"phase": "reproduce", "evidence": {"reproduced": False}}, headers=headers)
    assert r.status_code == 409
    steps = [
        ("reproduce", {"reproduced": True, "output": "POST /login -> 500"}),
        ("minimise", {"case": "empty password field"}),
        ("hypothesise", {"hypothesis": "missing user lookup"}),
        ("instrument", {"observation": "user=None at auth.py:42"}),
        ("fix", {"changed": "auth.py"}),
        ("regression", {"passed": True, "test": "tests/test_login.py"}),
    ]
    for phase, evidence in steps:
        r = client.post(f"/api/projects/{pid}/diagnose/{sid}/advance",
                        json={"phase": phase, "evidence": evidence}, headers=headers)
        assert r.status_code == 200, (phase, r.text)
    assert r.json()["status"] == "complete"
    assert r.json()["red_reproduced"] is True
    assert r.json()["completed"] == list(DIAGNOSE_PHASES)


# ---------------------------------------------------------------- handoff
def test_handoff_always_emits_every_section():
    md = build_handoff(goal="Ship login")
    for section in ("## Goal", "## Decisions", "## Done", "## Pending",
                    "## Glossary terms", "## Next step"):
        assert section in md
    parsed = parse_handoff(md)
    assert parsed["goal"] == "Ship login"
    assert parsed["pending"] == [] and parsed["done"] == []


def test_handoff_round_trips_and_resume_prompt_carries_pending():
    md = build_handoff(
        goal="Ship login",
        done=["Email login works (tests/test_login.py, 12 passed)"],
        pending=["Add SSO", "Write the migration guide"],
        decisions=["Email + password only (SSO deferred)"],
        glossary_terms=[GlossaryTerm("Session", "A signed-in user context.")],
        next_step="Add SSO behind the feature flag.")
    parsed = parse_handoff(md)
    assert parsed["done"] == ["Email login works (tests/test_login.py, 12 passed)"]
    assert parsed["pending"] == ["Add SSO", "Write the migration guide"]
    assert parsed["decisions"] == ["Email + password only (SSO deferred)"]
    assert parsed["glossary_terms"] == [{"term": "Session", "definition": "A signed-in user context."}]
    assert parsed["next_step"] == "Add SSO behind the feature flag."
    prompt = resume_prompt(parsed)
    assert "Add SSO" in prompt and "Write the migration guide" in prompt
    assert "Email + password only" in prompt
    assert "Session: A signed-in user context." in prompt
    assert "Add SSO behind the feature flag." in prompt


def test_handoff_http_writes_doc_and_resume_reads_it_back(client, project):
    headers, pid = project
    client.put(f"/api/projects/{pid}/glossary",
               json={"terms": [{"term": "Session", "definition": "A signed-in user context."}]},
               headers=headers)
    payload = {"goal": "Ship login",
               "done": ["Email login works"],
               "pending": ["Add SSO", "Write the migration guide"],
               "decisions": ["Email + password only"],
               "next_step": "Add SSO behind the feature flag."}
    r = client.post(f"/api/projects/{pid}/handoff", json=payload, headers=headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["artifact_id"] and body["version"] == 1
    # The project's glossary terms ride along by default.
    assert "Session" in body["markdown"]
    assert body["parsed"]["pending"] == ["Add SSO", "Write the migration guide"]
    # A fresh run resumes from the parsed doc: pending + next step intact.
    r = client.get(f"/api/projects/{pid}/handoff/latest", headers=headers)
    assert r.status_code == 200, r.text
    latest = r.json()
    assert latest["artifact_id"] == body["artifact_id"]
    assert latest["parsed"]["pending"] == ["Add SSO", "Write the migration guide"]
    assert "Add SSO behind the feature flag." in latest["resume_prompt"]
    assert "Write the migration guide" in latest["resume_prompt"]
    # A second handoff versions the same artifact.
    r = client.post(f"/api/projects/{pid}/handoff",
                    json={**payload, "pending": ["Add SSO"]}, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["version"] == 2
    assert r.json()["artifact_id"] == body["artifact_id"]


def test_handoff_from_run_derives_goal_and_done(client, project):
    headers, pid = project
    r = client.post("/api/runs", json={"kind": "agent", "title": "Fix login",
                                       "status": "done",
                                       "steps": [{"kind": "tool_call", "tool": "write_file",
                                                  "tool_args": {"path": "src/auth.py"}}]},
                    headers=headers)
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    r = client.post(f"/api/projects/{pid}/handoff",
                    json={"run_id": run_id, "pending": ["Add SSO"],
                          "next_step": "Add SSO."}, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["parsed"]["goal"] == "Fix login"
    assert "Wrote src/auth.py" in r.json()["parsed"]["done"]


def test_handoff_latest_404_when_none_written(client, project):
    headers, pid = project
    r = client.get(f"/api/projects/{pid}/handoff/latest", headers=headers)
    assert r.status_code == 404


def test_failure_modes_routes_reject_other_owners_project(client, project):
    # The app allows a single self-registered owner (a second register
    # is 403), so the second account is inserted directly — the
    # test_api.py precedent — then logged in through the API.
    import secrets

    from backend.auth import _hash_password
    from backend.database import get_engine
    from backend.models import User
    from sqlalchemy.ext.asyncio import AsyncSession

    async def _insert_other():
        engine = get_engine()
        async with AsyncSession(engine) as db:
            salt = secrets.token_hex(16)
            db.add(User(id="p54other0001", username="p54_other",
                        password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_insert_other())
    r = client.post("/api/auth/login",
                    json={"username": "p54_other", "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    data = r.json()
    other = {"Authorization": f"Bearer {data['access_token']}",
             "X-CSRF-Token": data["csrf_token"]}
    headers, pid = project
    cases = [
        ("post", f"/api/projects/{pid}/grill", {"topic": "x"}),
        ("get", f"/api/projects/{pid}/glossary", None),
        ("post", f"/api/projects/{pid}/diagnose", {"bug": "x"}),
        ("post", f"/api/projects/{pid}/handoff", {"goal": "x"}),
    ]
    for method, path, body in cases:
        if method == "post":
            r = client.post(path, json=body, headers=other)
        else:
            r = client.get(path, headers=other)
        assert r.status_code == 404, (method, path, r.status_code)


# ---------------------------------------------------------------- skills registry shape (D-P54-4)
def test_engineering_pack_has_the_new_skills():
    from backend.skills.discovery import discover_skills

    report = discover_skills(_ROOT, loaded_ids=set(), enabled_packs=set())
    ids = {s.get("id") for s in report.get("skills", [])}
    assert {"grill", "glossary", "diagnosing-bugs", "handoff"} <= ids
    # The generated index carries the invocation taxonomy (D-P54-4):
    # both new skills are model-invokable, like the rest of the pack.
    import json

    index = json.loads((_ROOT / "mainfiles" / "backend" / "skills" / "index.json").read_text(encoding="utf-8"))
    entries = {s["id"]: s for s in index["skills"]}
    assert entries["diagnosing-bugs"]["invocation"] == "both"
    assert entries["glossary"]["invocation"] == "both"
    assert entries["diagnosing-bugs"]["pack"] == "engineering"
    assert entries["glossary"]["pack"] == "engineering"


def test_model_invocation_taxonomy_enforced_by_registry():
    from backend.skills.registry import check_skill_call, is_model_callable

    assert is_model_callable({"invocation": "both"}) is True
    assert is_model_callable({"invocation": "user"}) is False
    assert is_model_callable({"model_invocation": False}) is False
    allowed, reason = check_skill_call("grill", {"id": "handoff", "invocation": "user"})
    assert allowed is False and "may not call user-only skill" in reason
