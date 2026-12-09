"""P3-16 tests: crew mode — coordinator + workers in isolated git worktrees.

Covers, with non-vacuity throughout:
* the strict sub-task parser (a mock echo parses to zero — never fake
  sub-tasks from the prompt template) + LLM decomposition via an injected
  completer;
* the worker diff (tracked + untracked files) and line-anchored review
  validation against it;
* worktree create/cleanup (branch deleted with the worktree);
* the engine with an injected worker runner: two workers in separate
  worktrees do NOT interfere (one worker's file edit is invisible to the
  other's tree and to the main checkout), merged results are attributed
  per worker on the coordinator transcript, budget exhaustion stops
  further workers, a failed worker is reported not fatal, cancel stops
  pending workers, crash reconciliation orphans worktrees;
* the API with the REAL loop + mock provider: a crew run end to end
  (workers appear with worktrees, results merge into the coordinator
  chat), decompose falls back honestly under the mock, the P3-3 hard
  stop refuses a crew, repos outside the workspace / non-repos are
  refused, review notes keep/reject + rerun in the kept worktree.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
# The mock provider needs BOTH flags (providers/mock_provider.py:
# mock_enabled) — the isolated runner does not set SANGAM_MOCK_PROVIDER.
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.crew import (  # noqa: E402
    CrewError,
    cleanup_crew_worktree,
    create_crew_worktree,
    decompose_task,
    parse_subtasks,
    reconcile_interrupted_crews,
    run_crew,
    worker_diff,
)

MOCK_MODEL = "mock::smoke-test"


# ---------------------------------------------------------------------------
# Setup helpers
# ---------------------------------------------------------------------------

def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   capture_output=True, text=True)


def _make_repo(ws: Path, name: str = "demo-repo") -> Path:
    repo = ws / name
    repo.mkdir(parents=True)
    _git("init", "-q", cwd=repo)
    _git("config", "user.email", "crew-test@example.com", cwd=repo)
    _git("config", "user.name", "Crew Test", cwd=repo)
    (repo / "greet.py").write_text(
        "def greet(name):\n    return f'Hello {name}'\n", encoding="utf-8")
    _git("add", ".", cwd=repo)
    _git("commit", "-qm", "initial", cwd=repo)
    return repo


def _setup_db(tmp_path, monkeypatch):
    import backend.crew  # noqa: F401 — register crew_runs on Base.metadata
    import backend.models  # noqa: F401 — register users / agent_runs
    import backend.run_guardrails  # noqa: F401 — register run_budgets
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p16-test.db")
    reset_engine_for_testing()
    engine = get_engine()

    async def _create_all():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return ws


async def _setup_db_async(tmp_path, monkeypatch):
    import backend.crew  # noqa: F401
    import backend.models  # noqa: F401 — register users / agent_runs
    import backend.run_guardrails  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p16-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return ws


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    ws = _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app()), ws


def _auth_headers(client, username="p16_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _user_id_async(username="p16_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        row = (await db.execute(
            select(User).where(User.username == username))).scalars().first()
        return row.id if row else ""


async def _make_user_async(username: str) -> str:
    """A real user row: AgentRun.user_id is a foreign key, so the
    engine tests cannot use invented user ids (FK violation)."""
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        user = User(username=username, password_salt="test-salt",
                    password_hash="test-hash")
        db.add(user)
        await db.commit()
        return user.id


# ---------------------------------------------------------------------------
# (a) Parser + decomposition
# ---------------------------------------------------------------------------

def test_parse_subtasks_strict_numbered_lines_only():
    assert parse_subtasks("1. Write the helper\n2) Add a test\n3. Docs") == [
        "Write the helper", "Add a test", "Docs"]
    # Prose, bullets, and unnumbered lines are ignored — never sub-tasks.
    assert parse_subtasks(
        "Here is the plan:\n- first do this\n- then that\nDone.") == []
    # Dedup + cap at MAX_WORKERS.
    assert parse_subtasks("\n".join(f"{i}. Task {i % 2}" for i in range(1, 9))) == [
        "Task 1", "Task 0"]


def test_parse_subtasks_mock_echo_is_zero():
    """Non-vacuity: the decomposition prompt contains no example numbered
    lines, so a provider that echoes the prompt (the mock) parses to
    zero — sub-tasks are never faked from the template."""
    from backend.crew import _DECOMPOSE_SYSTEM

    assert parse_subtasks(_DECOMPOSE_SYSTEM.format(max_workers=5)) == []
    assert "1." not in _DECOMPOSE_SYSTEM


@pytest.mark.asyncio
async def test_decompose_task_parses_llm_output_and_falls_back():
    async def _llm(task, model_id, db, user_id=None):
        return ("1. Write the farewell helper\n"
                "2. Add a test for it\n"
                "Some prose that is not a sub-task.\n")

    out = await decompose_task("Add a farewell helper", MOCK_MODEL, None,
                               completer=_llm)
    assert out["subtasks"] == ["Write the farewell helper",
                               "Add a test for it"]
    assert out["source"] == "llm"

    async def _prose(task, model_id, db, user_id=None):
        return "I would split this into a helper and a test."

    out = await decompose_task("Add a farewell helper", MOCK_MODEL, None,
                               completer=_prose)
    assert out["subtasks"] == []
    assert out["source"] == "fallback"


# ---------------------------------------------------------------------------
# (b) Worktree diff + create/cleanup
# ---------------------------------------------------------------------------

def test_worker_diff_covers_tracked_and_untracked(tmp_path, monkeypatch):
    ws = _setup_db(tmp_path, monkeypatch)
    repo = _make_repo(ws)
    wt = create_crew_worktree(repo, "abc123", 0)
    try:
        (Path(wt["path"]) / "greet.py").write_text(
            "def greet(name):\n    return f'Hello {name}'\n\n\n"
            "def farewell(name):\n    return f'Goodbye {name}'\n",
            encoding="utf-8")
        (Path(wt["path"]) / "notes.md").write_text(
            "# notes\nline two\n", encoding="utf-8")
        diff = worker_diff(repo, wt["path"])
        assert sorted(diff["files"]) == ["greet.py", "notes.md"]
        # The untracked file renders as a real unified diff so review
        # notes can anchor on it.
        assert "+++ b/notes.md" in diff["diff"]
        assert "@@ -0,0 +1,2 @@" in diff["diff"]
        assert "+++ b/greet.py" in diff["diff"]
        # And the annotation validator accepts a real line, rejects a
        # line the diff does not touch.
        from backend.worktrees import ReviewComment, annotate_diff

        verdict = annotate_diff(diff["diff"], [
            ReviewComment(file="notes.md", line=1, comment="good"),
            ReviewComment(file="notes.md", line=99, comment="nowhere"),
            ReviewComment(file="greet.py", line=5, comment="check"),
        ])
        assert [c["line"] for c in verdict["kept"]] == [1, 5]
        assert [c["line"] for c in verdict["rejected"]] == [99]
    finally:
        worker = {"worktree": wt}
        assert cleanup_crew_worktree(repo, worker)["removed"] is True
        assert not Path(wt["path"]).exists()
        branches = subprocess.run(
            ["git", "branch", "--list", "crew/abc123/w1"], cwd=repo,
            check=True, capture_output=True, text=True).stdout
        assert "crew/abc123/w1" not in branches


# ---------------------------------------------------------------------------
# (c) Engine with an injected worker runner
# ---------------------------------------------------------------------------

def _fake_runner_factory(tokens_per_worker=60, fail_index=None,
                         sleep_s=0.0, seen=None):
    async def _runner(*, subtask, worktree_path, worktree_rel, branch,
                      model_id, db, user_id, run_id, max_tokens, **kw):
        if seen is not None:
            seen.append({"subtask": subtask, "max_tokens": max_tokens,
                         "worktree_rel": worktree_rel})
        if sleep_s:
            await asyncio.sleep(sleep_s)
        index = int(worktree_rel.rsplit("-w", 1)[-1]) - 1
        if fail_index is not None and index == fail_index:
            return {"result": "partial work", "steps": [], "tokens": 10,
                    "cost_usd": 0.0, "error": "boom: tool failed"}
        marker = Path(worktree_path) / "result.md"
        marker.write_text(f"# {subtask}\n", encoding="utf-8")
        return {"result": f"did: {subtask}", "steps": [],
                "tokens": tokens_per_worker, "cost_usd": 0.001,
                "error": None}

    return _runner


async def _fake_completer(model_id, messages, db, user_id=None):
    # Echo the merge prompt back: the synthesis is only as complete as
    # the prompt it was built from, so a merge that dropped a worker
    # fails the attribution assertions below.
    return "MERGED :: " + messages[-1]["content"]


@pytest.mark.asyncio
async def test_two_workers_do_not_interfere(tmp_path, monkeypatch):
    """Non-vacuity: worker 1's file edit is invisible to worker 2's tree
    and to the main checkout — the isolation the batch claims."""
    ws = await _setup_db_async(tmp_path, monkeypatch)
    repo = _make_repo(ws)
    user_id = await _make_user_async("crew-user-1")
    seen: list[dict] = []
    crew = await run_crew(
        user_id=user_id, task="Add a farewell helper", repo=str(repo),
        subtasks=["Write the farewell helper", "Add a test for it"],
        model_id=MOCK_MODEL, db=None, worker_runner=_fake_runner_factory(
            seen=seen), completer=_fake_completer)
    assert crew["status"] == "done"
    assert len(crew["workers"]) == 2
    w1, w2 = crew["workers"]
    assert w1["status"] == "done" and w2["status"] == "done"
    assert w1["worktree"]["path"] != w2["worktree"]["path"]
    assert w1["worktree"]["branch"] != w2["worktree"]["branch"]
    # Default cleanup removed both worktrees + branches after the merge.
    assert not Path(w1["worktree"]["path"]).exists()
    assert not Path(w2["worktree"]["path"]).exists()
    # ...but the recorded diffs still show each worker's own file.
    assert w1["diff"]["files"] == ["result.md"]
    assert w2["diff"]["files"] == ["result.md"]
    assert w1["diff"]["diff"] != w2["diff"]["diff"]
    # The main checkout never saw either file.
    assert not (repo / "result.md").exists()
    main_status = subprocess.run(
        ["git", "status", "--porcelain=v1"], cwd=repo,
        check=True, capture_output=True, text=True).stdout
    assert main_status == ""
    # The merge carried BOTH workers (the fake completer echoes the
    # merge prompt, so a dropped worker would fail here).
    assert "Write the farewell helper" in crew["synthesis"]
    assert "Add a test for it" in crew["synthesis"]
    assert crew["synthesis_source"] == "llm"
    # The coordinator transcript attributes each result per worker.
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun

    async with AsyncSessionLocal() as db:
        row = await db.get(AgentRun, crew["coordinator_run_id"])
        steps = json.loads(row.steps_json or "[]")
    contents = [s.get("content", "") for s in steps]
    assert any(c.startswith("[Worker 1 · Write the farewell helper")
               and "did: Write the farewell helper" in c for c in contents)
    assert any(c.startswith("[Worker 2 · Add a test for it")
               and "did: Add a test for it" in c for c in contents)
    assert any(s.get("kind") == "done" and "MERGED ::" in s.get("content", "")
               for s in steps)
    # The per-worker cap travelled into the runner.
    assert seen[0]["max_tokens"] == 0  # no budget set in this run


@pytest.mark.asyncio
async def test_budget_exhaustion_stops_further_workers(tmp_path, monkeypatch):
    ws = await _setup_db_async(tmp_path, monkeypatch)
    repo = _make_repo(ws)
    user_id = await _make_user_async("crew-user-2")
    crew = await run_crew(
        user_id=user_id, task="Three small jobs", repo=str(repo),
        subtasks=["job one", "job two", "job three"],
        model_id=MOCK_MODEL, db=None, token_budget=100,
        worker_runner=_fake_runner_factory(tokens_per_worker=60),
        completer=_fake_completer)
    assert crew["status"] == "done"
    assert crew["partial"] is True
    assert "budget" in (crew["partial_reason"] or "")
    statuses = [w["status"] for w in crew["workers"]]
    assert statuses == ["done", "done", "skipped"]
    assert "budget exhausted" in (crew["workers"][2]["error"] or "")
    # The merge still happened over the two workers that ran.
    assert "job one" in crew["synthesis"]
    assert "job two" in crew["synthesis"]
    # The merge honestly names the skipped worker (SKIPPED + reason) —
    # a merge that silently dropped it would be the failure.
    assert "SKIPPED" in crew["synthesis"]
    assert "budget exhausted" in crew["synthesis"]
    assert crew["tokens"] == 120


@pytest.mark.asyncio
async def test_worker_failure_is_reported_not_fatal(tmp_path, monkeypatch):
    ws = await _setup_db_async(tmp_path, monkeypatch)
    repo = _make_repo(ws)
    user_id = await _make_user_async("crew-user-3")
    crew = await run_crew(
        user_id=user_id, task="Three jobs, one fails", repo=str(repo),
        subtasks=["job one", "job two", "job three"],
        model_id=MOCK_MODEL, db=None,
        worker_runner=_fake_runner_factory(fail_index=1),
        completer=_fake_completer)
    assert crew["status"] == "done"
    assert crew["partial"] is True
    assert [w["status"] for w in crew["workers"]] == ["done", "error", "done"]
    assert crew["workers"][1]["error"] == "boom: tool failed"
    assert "job one" in crew["synthesis"]
    assert "job three" in crew["synthesis"]


@pytest.mark.asyncio
async def test_too_many_subtasks_rejected(tmp_path, monkeypatch):
    ws = await _setup_db_async(tmp_path, monkeypatch)
    repo = _make_repo(ws)
    user_id = await _make_user_async("crew-user-4")
    with pytest.raises(CrewError, match="at most 5 workers"):
        await run_crew(
            user_id=user_id, task="Too much", repo=str(repo),
            subtasks=[f"job {i}" for i in range(6)],
            model_id=MOCK_MODEL, db=None,
            worker_runner=_fake_runner_factory(),
            completer=_fake_completer)


@pytest.mark.asyncio
async def test_cancel_stops_pending_workers(tmp_path, monkeypatch):
    ws = await _setup_db_async(tmp_path, monkeypatch)
    repo = _make_repo(ws)
    from backend.crew import CrewRun, _save_crew_fields
    from backend.database import AsyncSessionLocal
    from sqlalchemy import select

    user_id = await _make_user_async("crew-user-5")
    task = asyncio.create_task(run_crew(
        user_id=user_id, task="Slow jobs", repo=str(repo),
        subtasks=["job one", "job two", "job three"],
        model_id=MOCK_MODEL, db=None,
        worker_runner=_fake_runner_factory(sleep_s=0.3),
        completer=_fake_completer))
    # Wait until worker 1 is actually RUNNING, then cancel mid-flight.
    # (Cancelling the moment the row appears would skip worker 1 too —
    # the row exists before any worker spawns.)
    crew_id = None
    for _ in range(100):
        await asyncio.sleep(0.05)
        async with AsyncSessionLocal() as db:
            row = (await db.execute(
                select(CrewRun).where(CrewRun.status == "running")
            )).scalars().first()
        if (row is not None and row.workers()
                and row.workers()[0].get("status") == "running"):
            crew_id = row.id
            break
    assert crew_id is not None
    await _save_crew_fields(crew_id, status="cancelling")
    crew = await asyncio.wait_for(task, timeout=30)
    assert crew["status"] == "cancelled"
    assert crew["workers"][0]["status"] == "done"
    assert [w["status"] for w in crew["workers"][1:]] == [
        "skipped", "skipped"]


@pytest.mark.asyncio
async def test_reconcile_interrupted_crews_orphans_worktrees(
        tmp_path, monkeypatch):
    ws = await _setup_db_async(tmp_path, monkeypatch)
    repo = _make_repo(ws)
    wt = create_crew_worktree(repo, "deadbeef", 0)
    from backend.crew import CrewRun
    from backend.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        db.add(CrewRun(
            id="crew-deadbeef", user_id="user-crew-6",
            coordinator_run_id="run-deadbeef", repo=str(repo),
            task="crashed crew", status="running",
            workers_json=json.dumps([{
                "id": "crew-deadbeef-w1", "index": 0, "subtask": "job",
                "run_id": None, "worktree": wt, "status": "running",
                "result": "", "error": None, "tokens": 0, "cost_usd": 0.0,
                "diff": {"files": [], "diff": "", "truncated": False},
                "review_notes": [], "reruns": 0, "previous_results": [],
            }])))
        await db.commit()
    assert await reconcile_interrupted_crews() == 1
    async with AsyncSessionLocal() as db:
        row = await db.get(CrewRun, "crew-deadbeef")
        assert row.status == "interrupted"
        worker = row.workers()[0]
        assert worker["status"] == "interrupted"
        assert worker["worktree"].get("orphaned") is True
    # Nothing was auto-deleted at boot: the orphaned worktree is still
    # there for the user to remove by hand.
    assert Path(wt["path"]).exists()
    cleanup_crew_worktree(repo, {"worktree": wt})


# ---------------------------------------------------------------------------
# (d) API with the REAL loop + mock provider
# ---------------------------------------------------------------------------

def test_api_crew_full_run_mock(tmp_path, monkeypatch):
    client, ws = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    repo = _make_repo(ws)
    payload = {"task": "Add a farewell helper", "repo": "demo-repo",
               "subtasks": ["Write the farewell helper",
                            "Add a test for the farewell helper"],
               "model": MOCK_MODEL, "keep_worktrees": True}
    r = client.post("/api/crew/runs", headers=headers, json=payload)
    assert r.status_code == 201, r.text
    crew = r.json()
    assert crew["status"] == "done"
    assert crew["decomposition"] == "explicit"
    assert len(crew["workers"]) == 2
    w1, w2 = crew["workers"]
    assert w1["status"] == "done" and w2["status"] == "done"
    # Both worktrees are real, distinct git checkouts (kept).
    for w in (w1, w2):
        assert Path(w["worktree"]["path"]).is_dir()
        assert (Path(w["worktree"]["path"]) / "result.md").is_file()
        assert (Path(w["worktree"]["path"]) / "greet.py").is_file()
    listed = subprocess.run(
        ["git", "worktree", "list", "--porcelain"], cwd=repo,
        check=True, capture_output=True, text=True).stdout
    assert w1["worktree"]["path"] in listed
    assert w2["worktree"]["path"] in listed
    # The main checkout never saw the workers' files.
    assert not (repo / "result.md").exists()
    # The merge is on the coordinator run's transcript, per-worker.
    run = client.get(f"/api/runs/{crew['coordinator_run_id']}",
                     headers=headers).json()
    assert run["kind"] == "crew"
    contents = [s.get("content", "") for s in run["steps"]]
    assert any("[Worker 1 · Write the farewell helper" in c
               for c in contents)
    assert any("[Worker 2 · Add a test for the farewell helper" in c
               for c in contents)
    assert any(s.get("kind") == "done" for s in run["steps"])
    # The worker diff endpoint shows the real change set.
    diff = client.get(
        f"/api/crew/runs/{crew['id']}/workers/{w1['id']}/diff",
        headers=headers).json()
    assert diff["live"] is True
    assert diff["files"] == ["result.md"]
    assert "+++ b/result.md" in diff["diff"]
    # Review notes: a real line is kept, a line the diff does not
    # touch is rejected (listed, not silently stored).
    notes = client.post(
        f"/api/crew/runs/{crew['id']}/review-notes", headers=headers,
        json={"worker_id": w1["id"],
              "notes": [{"file": "result.md", "line": 1,
                         "comment": "Say which helper this records."},
                        {"file": "result.md", "line": 99,
                         "comment": "Nowhere."}]})
    assert notes.status_code == 200, notes.text
    body = notes.json()
    assert len(body["kept"]) == 1
    assert body["kept"][0]["line"] == 1
    assert len(body["rejected"]) == 1
    assert body["rejected"][0]["line"] == 99
    assert body["reran"] is False
    # ...and with rerun, the worker runs again in the SAME worktree
    # with the note as its instruction, and the merge regenerates.
    rerun = client.post(
        f"/api/crew/runs/{crew['id']}/review-notes", headers=headers,
        json={"worker_id": w1["id"],
              "notes": [{"file": "result.md", "line": 1,
                         "comment": "Mention the farewell helper."}],
              "rerun": True})
    assert rerun.status_code == 200, rerun.text
    rbody = rerun.json()
    assert rbody["reran"] is True
    assert len(rbody["kept"]) == 1
    worker = next(w for w in rbody["crew"]["workers"]
                  if w["id"] == w1["id"])
    assert worker["reruns"] == 1
    assert len(worker["review_notes"]) == 2
    assert len(worker["previous_results"]) == 1


def test_api_decompose_falls_back_honestly_under_mock(tmp_path, monkeypatch):
    client, ws = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post("/api/crew/decompose", headers=headers,
                    json={"task": "Add a farewell helper",
                          "model": MOCK_MODEL})
    assert r.status_code == 200, r.text
    body = r.json()
    # The mock echoes the prompt, which contains no numbered lines, so
    # the honest answer is zero sub-tasks + the raw echo — never fake
    # sub-tasks invented from the template.
    assert body["subtasks"] == []
    assert body["source"] == "fallback"
    assert "Add a farewell helper" in body["raw"]


def test_api_crew_rejects_bad_repo_and_too_many_workers(tmp_path, monkeypatch):
    client, ws = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    _make_repo(ws)
    base = {"task": "Do a thing", "model": MOCK_MODEL}
    r = client.post("/api/crew/runs", headers=headers,
                    json={**base, "repo": "no-such-repo",
                          "subtasks": ["one"]})
    assert r.status_code == 422, r.text
    r = client.post("/api/crew/runs", headers=headers,
                    json={**base, "repo": "/etc", "subtasks": ["one"]})
    assert r.status_code == 422, r.text
    r = client.post("/api/crew/runs", headers=headers,
                    json={**base, "repo": "demo-repo",
                          "subtasks": [f"job {i}" for i in range(6)]})
    assert r.status_code == 422, r.text
    assert "at most 5 workers" in r.text


def test_api_crew_budget_hard_stop_refuses(tmp_path, monkeypatch):
    client, ws = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    _make_repo(ws)
    user_id = asyncio.run(_user_id_async())

    async def _add_budget():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import RunBudget

        async with AsyncSessionLocal() as db:
            db.add(RunBudget(id="budget-p16", user_id=user_id,
                             scope="global", scope_id="", token_cap=10,
                             cost_cap_usd=0.0, hard_stop=True,
                             spent_tokens=10, spent_cost_usd=0.0))
            await db.commit()

    asyncio.run(_add_budget())
    r = client.post("/api/crew/runs", headers=headers,
                    json={"task": "Do a thing", "repo": "demo-repo",
                          "subtasks": ["one"], "model": MOCK_MODEL})
    assert r.status_code == 409, r.text
    assert "Budget hard stop" in r.text


def test_api_crew_cancel_rules(tmp_path, monkeypatch):
    client, ws = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    _make_repo(ws)
    r = client.post("/api/crew/runs", headers=headers,
                    json={"task": "Do a thing", "repo": "demo-repo",
                          "subtasks": ["one"], "model": MOCK_MODEL})
    assert r.status_code == 201, r.text
    crew_id = r.json()["id"]
    # A finished crew cannot be cancelled.
    r = client.post(f"/api/crew/runs/{crew_id}/cancel", headers=headers)
    assert r.status_code == 409, r.text
    r = client.post("/api/crew/runs/crew-nope/cancel", headers=headers)
    assert r.status_code == 404, r.text
    r = client.get("/api/crew/runs/crew-nope", headers=headers)
    assert r.status_code == 404, r.text
    # The list endpoint shows the crew.
    listed = client.get("/api/crew/runs", headers=headers).json()
    assert [c["id"] for c in listed["crews"]] == [crew_id]
