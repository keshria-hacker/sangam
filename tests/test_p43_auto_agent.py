"""P43-AUTO-AGENT: spec-workflow exactly-once siblings (P42 leftover).

Project spec create, chain converge (re-executes test commands),
bug create/fix/verify and idea create/advance duplicated rows or
re-ran commands per retry with no client idempotency key; two
different intents could also race the same chain (duplicate fix
rounds, position collisions, cap bypass). A verified bug could be
flipped to another verdict by a later verify. Test-command output
rode back and into stored rows unscrubbed, and ``shlex.split``
ate Windows backslash paths. The deferred-approval tray decided
check-then-set with no lock. Weaker-model automation drafts with
numeric node ids, cased/hyphenated step types or a config nested
as a JSON string were refused instead of repaired (drafts still
never saved or activated). Email still has NO agent send tool.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sys
import threading
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_LEAK = "access_key=leak-43"


def _run(coro):
    return asyncio.run(coro)


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.distribution  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.polish_cluster  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p43user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _concurrent(client, path, headers, bodies):
    results = []

    def _post(body):
        results.append(client.post(path, headers=headers, json=body))

    threads = [threading.Thread(target=_post, args=(b,)) for b in bodies]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


_SPEC = {
    "title": "Login + export",
    "problem": "Users need to log in and export their data.",
    "goals": ["Log in with email and password", "Export data as CSV"],
    "constraints": ["No new tables"],
    "principles": ["Tests before code"],
    "plan": {"research": "Use the existing session scheme.",
             "data_model": "User(id, email)",
             "contracts": "POST /api/export",
             "quickstart": "1. Register 2. Log in"},
    "tasks": [
        {"title": "Implement login", "files": ["src/auth.py"],
         "parallel": False, "covers": ["FR-001"],
         "test_command": "true"},
        {"title": "Implement export", "files": ["src/export.py"],
         "parallel": True, "covers": ["FR-002", "FR-003"],
         "test_command": "true"},
    ],
}


def _project_and_spec(client, h, key="spec-1"):
    r = client.post("/api/projects", json={"name": "P43 project"},
                    headers=h)
    assert r.status_code == 201, r.text
    project_id = r.json()["id"]
    r = client.post(f"/api/projects/{project_id}/specs",
                    json={**_SPEC, "idempotency_key": key}, headers=h)
    assert r.status_code == 201, r.text
    return project_id, r.json()["pipeline_id"]


def test_spec_create_exactly_once_concurrent(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p43a.db")
    h = _auth(client)
    r = client.post("/api/projects", json={"name": "P43"}, headers=h)
    project_id = r.json()["id"]
    body = {**_SPEC, "idempotency_key": "spec-intent-1"}
    results = _concurrent(
        client, f"/api/projects/{project_id}/specs", h, [body] * 4)
    # One winner; twins replay (200) or answer still-running (409).
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text for r in results]
    assert all(r.status_code in (200, 409) for r in results
               if r is not winners[0])
    replay = client.post(f"/api/projects/{project_id}/specs",
                         json=body, headers=h)
    assert replay.status_code == 200, replay.text
    assert replay.json()["deduplicated"] is True
    assert replay.json()["pipeline_id"] == winners[0].json()["pipeline_id"]
    specs = client.get(f"/api/projects/{project_id}/specs",
                       headers=h).json()
    assert len(specs) == 1


def test_bug_idea_create_and_advance_exactly_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p43b.db")
    h = _auth(client)
    _project, pid = _project_and_spec(client, h)

    bug_body = {"title": "Crash on save", "symptoms": "500",
                "idempotency_key": "bug-1"}
    results = _concurrent(client, f"/api/engineering/{pid}/chain/bugs",
                          h, [bug_body] * 4)
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text for r in results]
    assert all(r.status_code in (200, 409) for r in results
               if r is not winners[0])
    replay = client.post(f"/api/engineering/{pid}/chain/bugs",
                         json=bug_body, headers=h)
    assert replay.json()["id"] == winners[0].json()["id"]
    assert replay.json()["deduplicated"] is True
    bugs = client.get(f"/api/engineering/{pid}/chain/bugs",
                      headers=h).json()
    assert len(bugs) == 1

    idea_body = {"title": "Dark mode", "problem": "glare",
                 "idempotency_key": "idea-1"}
    results = _concurrent(client, f"/api/engineering/{pid}/chain/ideas",
                          h, [idea_body] * 4)
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text for r in results]
    assert all(r.status_code in (200, 409) for r in results
               if r is not winners[0])
    idea_id = winners[0].json()["id"]
    replay = client.post(f"/api/engineering/{pid}/chain/ideas",
                         json=idea_body, headers=h)
    assert replay.json()["id"] == idea_id

    # Out-of-order advance is a pre-effect refusal: the intent is
    # not burned, so the same key then advances for real.
    bad = client.post(
        f"/api/engineering/{pid}/chain/ideas/{idea_id}/advance",
        json={"stage": "define", "idempotency_key": "adv-1"}, headers=h)
    assert bad.status_code == 422, bad.text
    ok = client.post(
        f"/api/engineering/{pid}/chain/ideas/{idea_id}/advance",
        json={"stage": "research", "artifact": "notes",
              "idempotency_key": "adv-1"}, headers=h)
    assert ok.status_code == 200, ok.text
    replay = client.post(
        f"/api/engineering/{pid}/chain/ideas/{idea_id}/advance",
        json={"stage": "research", "artifact": "notes",
              "idempotency_key": "adv-1"}, headers=h)
    assert replay.status_code == 200, replay.text
    assert replay.json()["deduplicated"] is True
    assert replay.json()["row_id"] == ok.json()["row_id"]
    ideas = client.get(f"/api/engineering/{pid}/chain/ideas",
                       headers=h).json()
    assert len(ideas) == 1 and ideas[0]["stage"] == "research"


def test_bug_fix_exactly_once_busy_guard_and_scrub(tmp_path, monkeypatch):
    from backend import pipeline_agents

    calls = []

    def fake_run_tests(command, timeout=300):
        calls.append(command)
        time.sleep(0.3)
        return True, f"all green {_LEAK}"

    monkeypatch.setattr(pipeline_agents, "run_tests", fake_run_tests)
    client = _db_client(tmp_path, monkeypatch, "p43c.db")
    h = _auth(client)
    _project, pid = _project_and_spec(client, h)
    bug = client.post(f"/api/engineering/{pid}/chain/bugs",
                      json={"title": "Crash", "idempotency_key": "b1"},
                      headers=h).json()

    body = {"test_command": "pytest -q", "note": f"fixed {_LEAK}",
            "idempotency_key": "fix-1"}
    results = _concurrent(
        client, f"/api/engineering/{pid}/chain/bugs/{bug['id']}/fix",
        h, [body] * 4)
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text for r in results]
    assert all(r.status_code in (200, 409) for r in results)
    assert len(calls) == 1, calls
    assert winners[0].json()["fix_round"] == 1
    for r in results:
        assert _LEAK not in r.text
    replay = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug['id']}/fix",
        json=body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["fix_round"] == 1
    assert len(calls) == 1

    # A different intent racing the same chain is refused plainly
    # before it can run the command or mint a duplicate round.
    bodies = [{"test_command": "pytest -q", "idempotency_key": "fix-2"},
              {"test_command": "pytest -q", "idempotency_key": "fix-3"}]
    results = _concurrent(
        client, f"/api/engineering/{pid}/chain/bugs/{bug['id']}/fix",
        h, bodies)
    assert sorted(r.status_code for r in results) == [200, 409], \
        [r.text for r in results]
    assert len(calls) == 2, calls
    bugs = client.get(f"/api/engineering/{pid}/chain/bugs",
                      headers=h).json()
    assert bugs[0]["fix_attempts"] == 2

    # Stored chain rows carry no labelled secret either.
    async def _rows():
        from backend.database import AsyncSessionLocal
        from backend.spec_chain import SpecChainArtifact
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            rows = await db.execute(select(SpecChainArtifact).where(
                SpecChainArtifact.pipeline_id == pid))
            return [r.artifact for r in rows.scalars().all()]

    assert all(_LEAK not in (a or "") for a in _run(_rows()))


def test_converge_exactly_once_and_verify_terminal(tmp_path, monkeypatch):
    from backend import pipeline_agents

    calls = []

    def fake_run_tests(command, timeout=300):
        calls.append(command)
        return True, f"green {_LEAK}"

    monkeypatch.setattr(pipeline_agents, "run_tests", fake_run_tests)
    client = _db_client(tmp_path, monkeypatch, "p43d.db")
    h = _auth(client)
    _project, pid = _project_and_spec(client, h)

    body = {"idempotency_key": "conv-1"}
    results = _concurrent(
        client, f"/api/engineering/{pid}/chain/converge", h, [body] * 4)
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text for r in results]
    assert all(r.status_code in (200, 409) for r in results)
    assert winners[0].json()["status"] == "converged"
    assert len(calls) == 2, calls  # two tasks, measured once
    for r in results:
        assert _LEAK not in r.text
    replay = client.post(f"/api/engineering/{pid}/chain/converge",
                         json=body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert len(calls) == 2

    # Verify: same verdict answers the record, a different verdict
    # cannot flip a verified (closed) bug.
    bug = client.post(f"/api/engineering/{pid}/chain/bugs",
                      json={"title": "Crash", "idempotency_key": "b1"},
                      headers=h).json()
    client.post(f"/api/engineering/{pid}/chain/bugs/{bug['id']}/fix",
                json={"test_command": "pytest -q",
                      "idempotency_key": "f1"}, headers=h)
    v = client.post(f"/api/engineering/{pid}/chain/bugs/{bug['id']}/verify",
                    json={"verdict": "verified", "evidence": "green",
                          "idempotency_key": "v1"}, headers=h)
    assert v.status_code == 200, v.text
    again = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug['id']}/verify",
        json={"verdict": "verified", "evidence": "green",
              "idempotency_key": "v2"}, headers=h)
    assert again.status_code == 200, again.text
    assert again.json()["row_id"] == v.json()["row_id"]
    flip = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug['id']}/verify",
        json={"verdict": "failed", "evidence": "regressed",
              "idempotency_key": "v3"}, headers=h)
    assert flip.status_code == 409, flip.text
    bugs = client.get(f"/api/engineering/{pid}/chain/bugs",
                      headers=h).json()
    assert bugs[0]["status"] == "verified"


def test_windows_test_command_split_and_output_scrub(tmp_path, monkeypatch):
    from backend.pipeline_agents import run_tests, split_test_command

    assert split_test_command(
        r'"C:\Program Files\Python\python.exe" -m pytest C:\work\tests',
        windows=True) == [r"C:\Program Files\Python\python.exe",
                          "-m", "pytest", r"C:\work\tests"]
    assert split_test_command(r"python C:\Users\me\test_x.py",
                              windows=True) == \
        ["python", r"C:\Users\me\test_x.py"]
    # A drive-letter path is a Windows path on any host.
    assert split_test_command(r"python C:\Users\me\test_x.py") == \
        ["python", r"C:\Users\me\test_x.py"]
    # POSIX quoting is unchanged.
    assert split_test_command("python -m pytest 'my tests/'",
                              windows=False) == \
        ["python", "-m", "pytest", "my tests/"]

    monkeypatch.setenv("P43_LEAK", _LEAK)
    passed, out = run_tests(
        f"{sys.executable} -c \"import os; print(os.environ['P43_LEAK'])\"")
    assert passed
    assert _LEAK not in out


def test_approval_decide_exactly_once_under_race():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    channel = AsyncApprovalChannel()
    item = channel.defer("run-1", "file_delete", {"path": "x.txt"})

    # Force the check-then-set window open deterministically: both
    # deciders read "pending" before either may write (pre-fix).
    real = channel._items[item.id]
    barrier = threading.Barrier(2)
    seen_threads: set[int] = set()

    class _Racing:
        def __init__(self, wrapped):
            object.__setattr__(self, "_wrapped", wrapped)

        @property
        def status(self):
            tid = threading.get_ident()
            if tid not in seen_threads:
                seen_threads.add(tid)
                value = self._wrapped.status
                with contextlib.suppress(
                        threading.BrokenBarrierError):
                    barrier.wait(timeout=1.0)
                return value
            return self._wrapped.status

        @status.setter
        def status(self, value):
            self._wrapped.status = value

        def __getattr__(self, name):
            return getattr(self._wrapped, name)

        def __setattr__(self, name, value):
            setattr(self._wrapped, name, value)

    channel._items[item.id] = _Racing(real)
    results = []
    threads = [
        threading.Thread(
            target=lambda a=a: results.append(channel.decide(item.id, a)))
        for a in (True, False)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(1 for r in results if r["ok"]) == 1, results
    assert real.status in ("approved", "denied")


def test_ai_draft_repairs_numeric_ids_types_and_string_config(monkeypatch):
    from backend import llm
    from backend.workflows import ai_assist

    reply = json.dumps({"name": "Hi", "definition": {
        "nodes": [
            {"id": 1, "type": "Trigger", "config": "{}"},
            {"id": 2, "type": "http-fetch",
             "config": json.dumps({"url": "https://example.com"})},
            {"id": 3, "type": "transform", "config": {"op": "upper"}},
        ],
        "edges": [{"from": 1, "to": 2}, {"from": 2, "to": 3}],
    }})

    async def fake_default(db, user_id=None):
        return "mock::weak"

    async def fake_stream(model, messages, db, temperature=0.7,
                          user_id=None):
        yield reply

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)
    draft = _run(ai_assist("draft", "say hi", db=object(), user_id="u1"))
    # Repaired, still never saved or activated by the draft path.
    assert draft["saved"] is False and draft["activated"] is False
    nodes = draft["definition"]["nodes"]
    assert [n["id"] for n in nodes] == ["1", "2", "3"]
    assert [n["type"] for n in nodes] == ["trigger", "http_fetch",
                                          "transform"]
    assert nodes[1]["config"] == {"url": "https://example.com"}
    assert draft["definition"]["edges"] == [{"from": "1", "to": "2"},
                                            {"from": "2", "to": "3"}]


def test_email_has_no_agent_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
