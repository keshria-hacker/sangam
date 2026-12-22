"""Phase 3 batch P3-15 — learnings-as-files + blast radius + decision guard.

Non-vacuity throughout:
* a learning that contradicts a change BLOCKS it — the conflict quotes
  the original decision + reason + decider — while a non-contradicting
  change passes silently (no conflict, no extra step);
* a scope-matched learning with no contradicting keyword is "relevant",
  never a block;
* an override recorded for a run unblocks that run only (another run
  still blocks);
* blast radius lists REAL dependents from the graph (a caller in
  another file, built from a real two-file workspace);
* the agent loop injects the learning into the run's context, yields a
  blast-radius step after an edit, and holds finalisation (no answer
  step) on a contradicting change;
* the API round-trips a learning end to end, and the blast-radius
  endpoint lists real dependents.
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

from backend import learnings as lib  # noqa: E402

USER = "p315_user"
OTHER = "p315_other"


@pytest.fixture
def learn_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_LEARNINGS_DIR", str(tmp_path / "learnings"))
    return tmp_path / "learnings"


def _decision(learn_dir, **overrides):
    kwargs = {
        "title": "Never delete the migration chain",
        "body": "Do not delete or rewrite Alembic migrations; add a new "
                "revision instead.",
        "kind": "decision",
        "scope": "project",
        "scope_id": "proj-1",
        "decided_by": USER,
        "applies_to": ["mainfiles/backend/alembic/*", "alembic"],
        "contradicts": ["delete migration", "rewrite migration"],
        "reason": "Parallel batches share the chain; a rewrite breaks them.",
    }
    kwargs.update(overrides)
    return lib.save_learning(**kwargs)


# ------------------------------------------------------------ store: files
def test_save_lists_and_reads_a_learning_as_a_file(learn_dir):
    row = _decision(learn_dir)
    assert (learn_dir / row["filename"]).is_file()
    assert row["type"] == "learning"
    assert row["kind"] == "decision"
    assert row["scope"] == "project"
    assert row["applies_to"] == ["mainfiles/backend/alembic/*", "alembic"]
    assert row["contradicts"] == ["delete migration", "rewrite migration"]
    assert row["reason"].startswith("Parallel batches")
    assert row["superseded"] is False
    listed = lib.list_learnings(user_id=USER)
    assert [r["filename"] for r in listed] == [row["filename"]]
    assert lib.read_learning(row["filename"])["title"] == row["title"]
    assert lib.read_learning("../escape.md") is None
    assert lib.read_learning("missing.md") is None


def test_personal_learnings_are_owner_only(learn_dir):
    lib.save_learning("My private rule", "Always lint first.",
                      scope="personal", scope_id=USER, decided_by=USER)
    lib.save_learning("Their private rule", "Always test first.",
                      scope="personal", scope_id=OTHER, decided_by=OTHER)
    mine = lib.list_learnings(user_id=USER)
    assert len(mine) == 1 and mine[0]["title"] == "My private rule"
    theirs = lib.list_learnings(user_id=OTHER)
    assert len(theirs) == 1 and theirs[0]["title"] == "Their private rule"


def test_supersede_writes_a_new_file_and_marks_the_old_one(learn_dir):
    old = _decision(learn_dir)
    old_text = (learn_dir / old["filename"]).read_text(encoding="utf-8")
    new = lib.supersede_learning(
        old["filename"], "Never delete the migration chain (v2)",
        "Do not delete, rewrite, or squash Alembic migrations.",
        decided_by=USER)
    assert new["filename"] != old["filename"]
    assert new["supersedes"] == old["filename"]
    # The old file is never edited in place (D-P315-2).
    assert (learn_dir / old["filename"]).read_text(encoding="utf-8") == old_text
    assert lib.read_learning(old["filename"])["superseded"] is True
    assert [r["filename"] for r in lib.list_learnings(user_id=USER)] == [new["filename"]]
    assert len(lib.list_learnings(user_id=USER, include_superseded=True)) == 2
    with pytest.raises(ValueError):
        lib.supersede_learning("missing.md", "x", "y")


def test_secret_bearing_learning_is_refused_and_stores_nothing(learn_dir):
    with pytest.raises(ValueError):
        lib.save_learning("Bad", 'api_key = "AKIAIOSFOD' + 'NN7EXAMPLE"',
                          decided_by=USER)
    assert list(learn_dir.glob("*.md")) == [] if learn_dir.exists() else True
    assert lib.list_learnings(user_id=USER) == []


def test_learnings_context_injects_applicable_only(learn_dir):
    _decision(learn_dir)
    lib.save_learning("Other project rule", "Use tabs.",
                      scope="project", scope_id="proj-2", decided_by=USER)
    lib.save_learning("My rule", "Run tests before commit.",
                      scope="personal", scope_id=USER, decided_by=USER)
    ctx = lib.learnings_context(user_id=USER, project_id="proj-1")
    assert "Never delete the migration chain" in ctx
    assert "Run tests before commit" in ctx
    assert "Other project rule" not in ctx
    assert lib.learnings_context(user_id=OTHER, project_id="proj-2") \
        .count("Other project rule") == 1
    assert lib.learnings_context(user_id="nobody") == ""


# ---------------------------------------------------------- decision check
def test_contradicting_change_blocks_with_decision_reason_decider(learn_dir):
    _decision(learn_dir)
    verdict = lib.check_change(
        ["mainfiles/backend/alembic/versions/abc.py"],
        "Plan: delete migration abc and rewrite the chain.",
        user_id=USER, project_id="proj-1", run_id="run-1")
    assert verdict["blocked"] is True
    assert len(verdict["conflicts"]) == 1
    conflict = verdict["conflicts"][0]
    assert conflict["title"] == "Never delete the migration chain"
    assert "Do not delete or rewrite Alembic migrations" in conflict["decision"]
    assert conflict["reason"].startswith("Parallel batches")
    assert conflict["decided_by"] == USER
    assert "delete migration" in conflict["matched_keywords"]
    assert "mainfiles/backend/alembic/*" in conflict["matched_applies_to"]
    text = lib.format_conflicts(verdict["conflicts"])
    assert "Never delete the migration chain" in text
    assert "Parallel batches" in text
    assert USER in text


def test_non_contradicting_change_passes_silently(learn_dir):
    _decision(learn_dir)
    # Same file scope, but nothing in the summary contradicts it: not
    # blocked — the learning surfaces as relevant only (D-P315-3).
    verdict = lib.check_change(
        ["mainfiles/backend/alembic/versions/abc.py"],
        "Add a new migration for the learnings table.",
        user_id=USER, project_id="proj-1", run_id="run-1")
    assert verdict["blocked"] is False and verdict["conflicts"] == []
    assert len(verdict["relevant"]) == 1
    # A change nowhere near the learning also passes.
    verdict = lib.check_change(
        ["mainfiles/frontend/js/app.js"], "Fix a button label.",
        user_id=USER, project_id="proj-1", run_id="run-1")
    assert verdict["blocked"] is False and verdict["conflicts"] == []


def test_scope_match_without_keyword_is_relevant_not_a_block(learn_dir):
    row = _decision(learn_dir, contradicts=[])
    verdict = lib.check_change(
        ["mainfiles/backend/alembic/versions/abc.py"],
        "Add a new migration.",
        user_id=USER, project_id="proj-1", run_id="run-1")
    assert verdict["blocked"] is False
    assert [r["learning_id"] for r in verdict["relevant"]] == [row["filename"]]


def test_override_unblocks_only_that_run(learn_dir):
    row = _decision(learn_dir)
    files = ["mainfiles/backend/alembic/versions/abc.py"]
    summary = "Delete migration abc."
    blocked = lib.check_change(files, summary, user_id=USER,
                               project_id="proj-1", run_id="run-1")
    assert blocked["blocked"] is True
    override = lib.record_override(
        row["filename"], "run-1", summary,
        "The migration was never applied anywhere; safe to remove.",
        user_id=USER)
    assert override["learning_id"] == row["filename"]
    assert override["run_id"] == "run-1"
    assert lib.check_change(files, summary, user_id=USER,
                            project_id="proj-1",
                            run_id="run-1")["blocked"] is False
    # A different run still blocks.
    assert lib.check_change(files, summary, user_id=USER,
                            project_id="proj-1",
                            run_id="run-2")["blocked"] is True
    assert [o["learning_id"] for o in lib.list_overrides(run_id="run-1")] \
        == [row["filename"]]
    with pytest.raises(ValueError):
        lib.record_override(row["filename"], "run-3", summary, "")
    with pytest.raises(ValueError):
        lib.record_override("missing.md", "run-3", summary, "why")


# ------------------------------------------------------------ blast radius
def test_blast_radius_lists_real_dependents_from_the_graph(tmp_path, learn_dir):
    from backend.code_graph import ensure_fresh_graph

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("def foo():\n    return 1\n", encoding="utf-8")
    (ws / "b.py").write_text("from a import foo\n\n\ndef baz():\n    return foo()\n", encoding="utf-8")
    (ws / "test_a.py").write_text("from a import foo\n\n\ndef test_foo():\n    assert foo() == 1\n", encoding="utf-8")
    ensure_fresh_graph(ws)
    result = lib.blast_radius_for_file("a.py", root=ws)
    assert result["found"] is True
    assert "b.py" in result["caller_files"]
    assert any(c.endswith("baz") for c in result["callers"])
    assert "test_a.py" in result["tests"]
    text = lib.format_blast_radius(result)
    assert "Blast radius for a.py" in text
    assert "b.py" in text
    assert "baz" in text
    # Unknown file: honest empty, never invented dependents.
    missing = lib.blast_radius_for_file("nope.py", root=ws)
    assert missing["found"] is False and missing["callers"] == []
    assert lib.format_blast_radius(missing) == ""


def test_blast_radius_without_a_cached_graph_reports_honestly(tmp_path):
    result = lib.blast_radius_for_file("a.py", root=tmp_path / "empty-ws")
    assert result["found"] is False
    assert "no cached code graph" in (result["error"] or "")


# ------------------------------------------------------- agent-loop wiring
class _FakeChoice:
    def __init__(self, message):
        self.message = message


class _FakeResp:
    def __init__(self, message):
        self.choices = [_FakeChoice(message)]


class _FakeMsg(dict):
    def get(self, k, d=None):
        return super().get(k, d)


def _fake_llm_factory(script):
    """script: list of messages returned in order, then a final done."""
    calls = {"n": 0}

    async def fake_llm(model_id, messages, tools, db, user_id=None):
        calls["n"] += 1
        calls.setdefault("messages", []).append(messages)
        idx = calls["n"] - 1
        if idx < len(script):
            return _FakeResp(_FakeMsg(script[idx]))
        return _FakeResp(_FakeMsg({"content": "Done.", "tool_calls": []}))

    fake_llm.calls = calls
    return fake_llm


@pytest.mark.asyncio
async def test_loop_injects_learnings_into_context(learn_dir, monkeypatch):
    import backend.code_agent as ca

    _decision(learn_dir)
    monkeypatch.setattr(
        ca, "_llm_with_tools",
        _fake_llm_factory([{"content": "Done.", "tool_calls": []}]))
    monkeypatch.setattr("backend.instincts.get_relevant_instincts",
                        lambda _task, _limit=4: [])
    steps = [s async for s in ca.run_agent(
        "add a migration", "openai::gpt-4o", db=None, user_id=USER,
        tool_names=[], max_iterations=3, project_id="proj-1")]
    assert steps[-1].kind == "answer"
    messages = ca._llm_with_tools.calls["messages"][0]
    system = next(m["content"] for m in messages if m["role"] == "system")
    assert "Never delete the migration chain" in system


@pytest.mark.asyncio
async def test_loop_yields_blast_radius_after_edit(learn_dir, monkeypatch):
    import backend.code_agent as ca
    import backend.learnings as learn_mod

    monkeypatch.setattr(
        ca, "_llm_with_tools",
        _fake_llm_factory([
            {"content": "Editing.", "tool_calls": [
                {"id": "1", "function": {
                    "name": "write_file",
                    "arguments": json.dumps({"path": "a.py", "content": "x"})}}]},
            {"content": "Edited a.py.", "tool_calls": []},
        ]))

    async def fake_tool(name, args):
        assert name == "write_file"
        return {"ok": True}
    monkeypatch.setattr(ca, "_execute_tool", fake_tool)
    monkeypatch.setattr("backend.instincts.get_relevant_instincts",
                        lambda _task, _limit=4: [])
    monkeypatch.setattr(
        learn_mod, "blast_radius_for_file",
        lambda path, _root=None: {
            "found": True, "file": path, "callers": ["b.py#baz"],
            "caller_files": ["b.py"], "tests": [], "layers": ["mainfiles"],
            "error": None})
    steps = [s async for s in ca.run_agent(
        "edit a.py", "openai::gpt-4o", db=None, user_id=USER,
        tool_names=["write_file"], max_iterations=5,
        approval_policy="automatic")]
    kinds = [s.kind for s in steps]
    assert "blast_radius" in kinds
    br = next(s for s in steps if s.kind == "blast_radius")
    assert "b.py" in br.content and "baz" in br.content
    assert "answer" in kinds


@pytest.mark.asyncio
async def test_loop_holds_finalisation_on_contradiction(learn_dir, monkeypatch):
    import backend.code_agent as ca

    _decision(learn_dir)
    monkeypatch.setattr(
        ca, "_llm_with_tools",
        _fake_llm_factory([
            {"content": "Editing.", "tool_calls": [
                {"id": "1", "function": {
                    "name": "write_file",
                    "arguments": json.dumps({
                        "path": "mainfiles/backend/alembic/versions/abc.py",
                        "content": "x"})}}]},
            {"content": "I will delete migration abc now.", "tool_calls": []},
        ]))

    async def fake_tool(name, args):
        return {"ok": True}
    monkeypatch.setattr(ca, "_execute_tool", fake_tool)
    monkeypatch.setattr("backend.instincts.get_relevant_instincts",
                        lambda _task, _limit=4: [])
    steps = [s async for s in ca.run_agent(
        "clean up migrations", "openai::gpt-4o", db=None, user_id=USER,
        tool_names=["write_file"], max_iterations=5, project_id="proj-1",
        run_id="run-1", approval_policy="automatic")]
    kinds = [s.kind for s in steps]
    assert "decision_conflict" in kinds
    assert "answer" not in kinds
    conflict = next(s for s in steps if s.kind == "decision_conflict")
    assert "Never delete the migration chain" in conflict.content
    assert USER in conflict.content
    assert steps[-1].kind == "error"
    assert "held" in steps[-1].content.lower()


@pytest.mark.asyncio
async def test_loop_passes_non_contradicting_change(learn_dir, monkeypatch):
    import backend.code_agent as ca

    _decision(learn_dir)
    monkeypatch.setattr(
        ca, "_llm_with_tools",
        _fake_llm_factory([
            {"content": "Editing.", "tool_calls": [
                {"id": "1", "function": {
                    "name": "write_file",
                    "arguments": json.dumps({
                        "path": "mainfiles/backend/alembic/versions/abc.py",
                        "content": "x"})}}]},
            {"content": "Added a new migration.", "tool_calls": []},
        ]))

    async def fake_tool(name, args):
        return {"ok": True}
    monkeypatch.setattr(ca, "_execute_tool", fake_tool)
    monkeypatch.setattr("backend.instincts.get_relevant_instincts",
                        lambda _task, _limit=4: [])
    steps = [s async for s in ca.run_agent(
        "add a migration", "openai::gpt-4o", db=None, user_id=USER,
        tool_names=["write_file"], max_iterations=5, project_id="proj-1",
        run_id="run-1", approval_policy="automatic")]
    kinds = [s.kind for s in steps]
    assert "decision_conflict" not in kinds
    assert "answer" in kinds


@pytest.mark.asyncio
async def test_loop_override_unblocks_the_same_run(learn_dir, monkeypatch):
    import backend.code_agent as ca

    row = _decision(learn_dir)
    lib.record_override(row["filename"], "run-1", "delete migration abc",
                        "Never applied anywhere.", user_id=USER)
    monkeypatch.setattr(
        ca, "_llm_with_tools",
        _fake_llm_factory([
            {"content": "Editing.", "tool_calls": [
                {"id": "1", "function": {
                    "name": "write_file",
                    "arguments": json.dumps({
                        "path": "mainfiles/backend/alembic/versions/abc.py",
                        "content": "x"})}}]},
            {"content": "I will delete migration abc now.", "tool_calls": []},
        ]))

    async def fake_tool(name, args):
        return {"ok": True}
    monkeypatch.setattr(ca, "_execute_tool", fake_tool)
    monkeypatch.setattr("backend.instincts.get_relevant_instincts",
                        lambda _task, _limit=4: [])
    steps = [s async for s in ca.run_agent(
        "clean up migrations", "openai::gpt-4o", db=None, user_id=USER,
        tool_names=["write_file"], max_iterations=5, project_id="proj-1",
        run_id="run-1", approval_policy="automatic")]
    kinds = [s.kind for s in steps]
    assert "decision_conflict" not in kinds
    assert "answer" in kinds


# ---------------------------------------------------------------- API routes
def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/api.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p315_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_learnings_api_round_trip_and_decision_check(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_LEARNINGS_DIR", str(tmp_path / "learnings"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.post("/api/learnings", json={
        "title": "Never delete the migration chain",
        "content": "Do not delete or rewrite Alembic migrations.",
        "kind": "decision", "scope": "project", "scope_id": "proj-1",
        "applies_to": ["mainfiles/backend/alembic/*"],
        "contradicts": ["delete migration"],
        "reason": "Parallel batches share the chain."}, headers=headers)
    assert r.status_code == 201, r.text
    learning_id = r.json()["filename"]
    r = client.get("/api/learnings", headers=headers)
    assert r.status_code == 200, r.text
    assert [x["filename"] for x in r.json()["learnings"]] == [learning_id]
    r = client.get(f"/api/learnings/{learning_id}", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "Never delete the migration chain"
    # Contradicting change blocks; a clean change passes.
    r = client.post("/api/learnings/check", json={
        "files": ["mainfiles/backend/alembic/versions/abc.py"],
        "summary": "Delete migration abc.", "project_id": "proj-1",
        "run_id": "run-9"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["blocked"] is True
    assert r.json()["conflicts"][0]["decided_by"]
    r = client.post("/api/learnings/check", json={
        "files": ["mainfiles/backend/alembic/versions/abc.py"],
        "summary": "Add a new migration.", "project_id": "proj-1",
        "run_id": "run-9"}, headers=headers)
    assert r.json()["blocked"] is False
    # Override, then the same run passes.
    r = client.post("/api/learnings/overrides", json={
        "learning_id": learning_id, "run_id": "run-9",
        "change_summary": "Delete migration abc.",
        "reason": "Never applied anywhere."}, headers=headers)
    assert r.status_code == 201, r.text
    r = client.post("/api/learnings/check", json={
        "files": ["mainfiles/backend/alembic/versions/abc.py"],
        "summary": "Delete migration abc.", "project_id": "proj-1",
        "run_id": "run-9"}, headers=headers)
    assert r.json()["blocked"] is False
    r = client.get("/api/learnings/overrides?run_id=run-9", headers=headers)
    assert r.status_code == 200, r.text
    assert len(r.json()["overrides"]) == 1
    # Context injection text carries the learning.
    r = client.get("/api/learnings/context?project_id=proj-1", headers=headers)
    assert r.status_code == 200, r.text
    assert "Never delete the migration chain" in r.json()["context"]
    # Supersede writes a replacement; the old one is superseded.
    r = client.post(f"/api/learnings/{learning_id}/supersede", json={
        "title": "Never delete the migration chain (v2)",
        "content": "Do not delete, rewrite, or squash migrations."},
        headers=headers)
    assert r.status_code == 201, r.text
    r = client.get("/api/learnings", headers=headers)
    assert [x["filename"] for x in r.json()["learnings"]] == [r.json()["learnings"][0]["filename"]]
    assert r.json()["learnings"][0]["supersedes"] == learning_id
    # Unknown learning / bad kind / missing override reason are errors.
    assert client.get("/api/learnings/nope.md", headers=headers).status_code == 404
    assert client.post("/api/learnings", json={
        "title": "x", "content": "y", "kind": "nope"},
        headers=headers).status_code == 422
    assert client.post("/api/learnings/overrides", json={
        "learning_id": learning_id, "run_id": "run-10",
        "change_summary": "x", "reason": ""},
        headers=headers).status_code == 422


def test_blast_radius_endpoint_lists_real_dependents(tmp_path, monkeypatch):
    from backend.config import settings

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("def foo():\n    return 1\n", encoding="utf-8")
    (ws / "b.py").write_text("from a import foo\n\n\ndef baz():\n    return foo()\n", encoding="utf-8")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    monkeypatch.setenv("SANGAM_LEARNINGS_DIR", str(tmp_path / "learnings"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.get("/api/code-graph/blast-radius?file=a.py", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["found"] is True
    assert "b.py" in body["caller_files"]
    assert any(c.endswith("baz") for c in body["callers"])
    r = client.get("/api/code-graph/blast-radius?file=nope.py", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["found"] is False
    assert r.json()["callers"] == []
