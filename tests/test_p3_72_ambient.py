"""Phase F P3-72 tests: ambient mechanisms (#53).

Pure logic (questions, miner, ranking, recap, lead report, dictation
stats, plan usage, repo templates) + API routes via TestClient
(strip feed, Always + revoke, question answer exactly-once, repo and
routine template instantiation, insights, lead report, plan usage).

Non-vacuity: failure modes are asserted (5 questions refused, invalid
answers refused, Always refused for gates, second answer 409,
unknown quota stays unknown, miner needs 3 repeats).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------------- pure

def test_question_validation_bounds():
    from backend.ambient_ops import validate_questions

    ok, errors = validate_questions([
        {"question": "Ship it?", "options": ["Yes", "No"]},
        {"question": "Which areas?", "options": ["API", "UI", "Docs"],
         "multi_select": True},
    ])
    assert errors == [] and [q["id"] for q in ok] == ["q1", "q2"]
    assert validate_questions([])[0] is None
    five = [{"question": f"Q{i}?", "options": ["a", "b"]} for i in range(5)]
    assert validate_questions(five)[0] is None
    assert validate_questions(
        [{"question": "Q?", "options": ["only"]}])[0] is None
    assert validate_questions(
        [{"question": "Q?", "options": ["a", "a"]}])[0] is None


def test_answer_validation():
    from backend.ambient_ops import validate_answers, validate_questions

    questions, _ = validate_questions([
        {"question": "Ship it?", "options": ["Yes", "No"]},
        {"question": "Areas?", "options": ["API", "UI"],
         "multi_select": True},
    ])
    answers, errors = validate_answers(
        questions, {"q1": ["Yes"], "q2": ["API", "UI"]})
    assert errors == [] and answers["q2"] == ["API", "UI"]
    assert validate_answers(questions, {"q1": ["Yes"]})[0] is None
    assert validate_answers(
        questions, {"q1": ["Maybe"], "q2": ["API"]})[0] is None
    assert validate_answers(
        questions, {"q1": ["Yes", "No"], "q2": ["API"]})[0] is None
    assert validate_answers(
        questions, {"q1": ["Yes"], "q2": ["API"], "q9": ["x"]})[0] is None


def test_miner_needs_three_repeats_and_clusters():
    from backend.ambient_ops import mine_repeated_tasks

    texts = [
        "summarize the weekly sales report please",
        "summarize weekly sales report for me",
        "please summarize the weekly sales report again",
        "write a poem about autumn leaves",
        "write a poem about autumn leaves",
    ]
    proposals = mine_repeated_tasks(texts)
    assert len(proposals) == 1
    assert proposals[0]["count"] == 3
    assert "sales" in proposals[0]["keywords"]
    assert mine_repeated_tasks(texts[:2]) == []
    assert mine_repeated_tasks([]) == []


def test_memory_effectiveness_ranking_basis():
    from backend.ambient_ops import memory_effectiveness

    now = datetime(2026, 12, 11, tzinfo=UTC)
    ranked = memory_effectiveness([
        {"id": "a", "content": "rarely used", "kind": "semantic",
         "importance": 0.9, "access_count": 0,
         "last_accessed": now - timedelta(days=90)},
        {"id": "b", "content": "often used", "kind": "semantic",
         "importance": 0.4, "access_count": 10,
         "last_accessed": now - timedelta(days=1)},
    ], now=now)
    assert [r["id"] for r in ranked] == ["b", "a"]
    assert "10 recall(s)" in ranked[0]["basis"]


def test_weekly_recap_aggregates_only_recorded():
    from backend.ambient_ops import weekly_recap

    now = datetime(2026, 12, 11, tzinfo=UTC)
    recap = weekly_recap(
        runs=[
            {"status": "done", "kind": "agent", "model": "m1",
             "title": "A", "tokens": 100, "cost_usd": 0.5, "steps": 3,
             "created_at": now - timedelta(days=1)},
            {"status": "error", "kind": "team", "model": "m1",
             "title": "B", "tokens": 50, "cost_usd": 0.25, "steps": 9,
             "created_at": now - timedelta(days=1)},
            {"status": "done", "kind": "agent", "model": "m2",
             "title": "old", "tokens": 999, "cost_usd": 9.0, "steps": 99,
             "created_at": now - timedelta(days=30)},
        ],
        approvals=[{"status": "approved", "created_at": now},
                   {"status": "pending", "created_at": now}],
        chats=2, messages=7, now=now)
    assert recap["runs"] == 2 and recap["tokens"] == 150
    assert recap["cost_usd"] == 0.75
    assert recap["approvals_decided"] == 1
    assert recap["approvals_pending"] == 1
    assert recap["top_model"] == {"model": "m1", "runs": 2}
    assert recap["longest_run"]["title"] == "B"
    assert "step count" in recap["longest_run"]["basis"]


def test_lead_report_consolidates():
    from backend.ambient_ops import lead_report

    report = lead_report(
        run_id="run-1",
        pipeline={"status": "needs-human", "fix_iterations": 2,
                  "fix_bound": 3, "unmet_goals": [{"goal": "tests pass"}]},
        verdicts=[{"stage": "verify", "reviewer_role": "reviewer",
                   "verdict": "fail",
                   "findings": [{"severity": "high",
                                 "summary": "missing test"}]}],
        run={"title": "Team run", "status": "needs-human",
             "tokens": 10, "cost_usd": 0.1})
    assert "needs you" in report["headline"]
    assert report["verdicts"] == {"fail": 1}
    assert report["findings"][0]["summary"] == "missing test"
    done = lead_report(run_id="r", pipeline={"status": "done",
                       "unmet_goals": []}, verdicts=[], run=None)
    assert "complete" in done["headline"]


def test_dictation_stats_and_streak():
    from backend.ambient_ops import dictation_stats

    stats = dictation_stats([
        {"date": "2026-12-09", "words": 60, "seconds": 30},
        {"date": "2026-12-10", "words": 60, "seconds": 30},
        {"date": "2026-12-11", "words": 120, "seconds": 60},
        {"date": "bad", "words": -5, "seconds": -1},
    ], today="2026-12-11")
    assert stats["words"] == 240
    assert stats["words_per_minute"] == 120.0
    assert stats["streak_days"] == 3
    assert dictation_stats([], today="2026-12-11")["streak_days"] == 0


def test_plan_usage_unknown_stays_unknown():
    from backend.ambient_ops import plan_usage

    out = plan_usage({
        "alpha": {"quota": None, "quota_exhausted": None},
        "beta": {"quota": {"used": 3, "limit": 10, "remaining": 7},
                 "quota_exhausted": None},
    })
    by_id = {p["provider"]: p for p in out["providers"]}
    assert by_id["alpha"]["known"] is False
    assert by_id["beta"]["known"] is True
    assert by_id["beta"]["remaining"] == 7
    assert plan_usage({})["any_known"] is False


def test_repo_templates_nine_and_wait_for_click():
    from backend.agent_templates import (
        AGENT_TEMPLATES,
        REPO_AGENT_TEMPLATES,
        build_system_prompt,
        validate_catalogue,
    )

    assert len(AGENT_TEMPLATES) == 20  # starter pin untouched
    assert len(REPO_AGENT_TEMPLATES) == 9
    assert {t.name for t in REPO_AGENT_TEMPLATES} == {
        "Night Shift", "PR Reviewer", "CI Fixer", "Issue Triage",
        "Deps & Security", "Ship Log", "Release Prep",
        "Memory Gardener", "Prod Watch"}
    for template in REPO_AGENT_TEMPLATES:
        assert template.output_waits_for_click is True
        assert template.suggested_approval_policy == "always_ask"
        assert "waits for the user's click" in build_system_prompt(template)
    assert validate_catalogue() == []


# ---------------------------------------------------------------- API

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/p372.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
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


def _auth(client, username="p372_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _seed_run(username, run_id="run-p372", title="Seed run"):
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun, User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(
            User.username == username))).scalars().first()
        db.add(AgentRun(id=run_id, user_id=user.id, kind="agent",
                        title=title, status="running", tokens=5,
                        cost_usd=0.01, steps_json="[]"))
        await db.commit()
        return user.id


async def _seed_approval(run_id, approval_id, tool):
    from backend.database import AsyncSessionLocal
    from backend.hooks import AgentApproval

    async with AsyncSessionLocal() as db:
        db.add(AgentApproval(id=approval_id, run_id=run_id, tool=tool,
                             args_json="{}", status="pending"))
        await db.commit()


def test_strip_always_and_revoke(client):
    h = _auth(client)
    asyncio.run(_seed_run("p372_user"))
    asyncio.run(_seed_approval("run-p372", "appr-p372", "read_file"))
    asyncio.run(_seed_approval("run-p372", "gate-p372", "stage_gate"))
    asyncio.run(_seed_approval("run-p372", "write-p372", "write_file"))

    strip = client.get("/api/approvals/strip", headers=h)
    assert strip.status_code == 200
    ids = {i["id"]: i for i in strip.json()["pending"]}
    assert ids["appr-p372"]["can_always"] is True
    assert ids["gate-p372"]["can_always"] is False
    assert ids["write-p372"]["can_always"] is False

    # Always refused for a gate.
    r = client.post("/api/approvals/gate-p372/always", headers=h)
    assert r.status_code == 422

    r = client.post("/api/approvals/appr-p372/always", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["choice"] == "allow_always"
    tools = {t["tool"]: t["choice"] for t in
             client.get("/api/permissions/tools", headers=h).json()["tools"]}
    assert tools["read_file"] == "allow_always"
    # Decided approvals leave the strip; second decision refused.
    ids = {i["id"] for i in
           client.get("/api/approvals/strip", headers=h).json()["pending"]}
    assert "appr-p372" not in ids
    assert client.post(
        "/api/approvals/appr-p372/always", headers=h).status_code == 409
    # Revoke returns to ask.
    r = client.put("/api/permissions/tools/read_file",
                   json={"choice": "ask"}, headers=h)
    assert r.status_code == 200 and r.json()["choice"] == "ask"


def test_questions_answer_exactly_once(client):
    h = _auth(client)
    asyncio.run(_seed_run("p372_user", run_id="run-q"))
    r = client.post("/api/approvals/questions", headers=h, json={
        "run_id": "run-q",
        "questions": [
            {"question": "Ship it?", "options": ["Yes", "No"]},
            {"question": "Areas?", "options": ["API", "UI"],
             "multi_select": True},
        ]})
    assert r.status_code == 201, r.text
    approval_id = r.json()["id"]
    strip = client.get("/api/approvals/strip", headers=h).json()
    item = next(i for i in strip["pending"] if i["id"] == approval_id)
    assert len(item["questions"]) == 2

    bad = client.post(f"/api/approvals/{approval_id}/answer", headers=h,
                      json={"answers": {"q1": ["Maybe"], "q2": ["API"]}})
    assert bad.status_code == 422
    ok = client.post(f"/api/approvals/{approval_id}/answer", headers=h,
                     json={"answers": {"q1": ["Yes"],
                                       "q2": ["API", "UI"]}})
    assert ok.status_code == 200, ok.text
    assert ok.json()["answers"] == {"q1": ["Yes"], "q2": ["API", "UI"]}
    again = client.post(f"/api/approvals/{approval_id}/answer", headers=h,
                        json={"answers": {"q1": ["No"], "q2": ["UI"]}})
    assert again.status_code == 409
    # Another account cannot see or answer it. (Second registration
    # is refused by design, so seed the user row and log in.)
    async def _seed_other():
        import secrets

        from backend.auth import _hash_password as hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User

        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="p372_other", password_salt=salt,
                        password_hash=hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed_other())
    login = client.post("/api/auth/login", json={
        "username": "p372_other", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    h2 = {"Authorization": f"Bearer {data['access_token']}",
          "X-CSRF-Token": data["csrf_token"]}
    strip2 = client.get("/api/approvals/strip", headers=h2).json()
    assert approval_id not in {i["id"] for i in strip2["pending"]}
    assert client.post("/api/approvals/questions", headers=h2, json={
        "run_id": "run-q",
        "questions": [{"question": "Q?", "options": ["a", "b"]}],
    }).status_code == 404


def test_repo_and_routine_templates_api(client):
    h = _auth(client)
    templates = client.get("/api/repo-agent-templates", headers=h).json()
    assert len(templates) == 9
    assert all(t["output_waits_for_click"] for t in templates)
    r = client.post("/api/repo-agent-templates/pr-reviewer/instantiate",
                    headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["agent"]["approval_policy"] == "always_ask"
    assert "waits for the user's click" in r.json()["agent"]["system_prompt"]
    assert client.post("/api/repo-agent-templates/nope/instantiate",
                       headers=h).status_code == 404

    routines = client.get("/api/routine-templates", headers=h).json()
    assert {t["slug"] for t in routines} == {
        "pr-triage-monday", "weekly-recap-monday"}
    r = client.post("/api/routine-templates/pr-triage-monday/instantiate",
                    headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["created"] is True and r.json()["enabled"] is False
    assert r.json()["trigger"] == "0 9 * * 1"
    again = client.post(
        "/api/routine-templates/pr-triage-monday/instantiate", headers=h)
    assert again.json()["created"] is False


def test_insights_and_lead_report_and_plan(client):
    h = _auth(client)
    user_id = asyncio.run(_seed_run("p372_user", run_id="run-insight"))

    async def _seed_more():
        from backend.database import AsyncSessionLocal
        from backend.models import Chat, Message
        from backend.team_pipeline import TeamPipelineRun, TeamVerdict

        async with AsyncSessionLocal() as db:
            chat = Chat(id="chatp372x", title="c", owner_id=user_id)
            db.add(chat)
            for i in range(3):
                db.add(Message(id=f"msgp372{i}", chat_id=chat.id,
                               role="user",
                               content="summarize the weekly sales report"))
            db.add(TeamPipelineRun(
                id="run-insight", user_id=user_id, status="done",
                fix_iterations=1, fix_bound=3, unmet_goals_json="[]"))
            db.add(TeamVerdict(
                run_ref="run-insight", user_id=user_id, stage="verify",
                reviewer_role="reviewer", verdict="pass",
                findings_json=json.dumps(
                    [{"severity": "low", "summary": "nit"}])))
            await db.commit()

    asyncio.run(_seed_more())

    repeated = client.get("/api/insights/repeated-tasks", headers=h).json()
    assert repeated["proposals"]
    assert repeated["proposals"][0]["count"] >= 3

    recap = client.get("/api/insights/weekly-recap", headers=h).json()
    assert recap["runs"] >= 1 and recap["messages"] >= 3

    memory = client.get("/api/insights/memory-effectiveness",
                        headers=h).json()
    assert "memories" in memory and "fixture-only" in memory["note"]

    report = client.get("/api/teams/pipeline/run-insight/lead-report",
                        headers=h)
    assert report.status_code == 200, report.text
    assert "complete" in report.json()["headline"]
    assert report.json()["findings"][0]["summary"] == "nit"
    assert client.get("/api/teams/pipeline/nope/lead-report",
                      headers=h).status_code == 404

    plan = client.get("/api/plan-usage", headers=h)
    assert plan.status_code == 200
    assert "providers" in plan.json() and "any_known" in plan.json()

    stats = client.post("/api/voice/dictation-stats", headers=h, json={
        "sessions": [{"date": "2026-12-11", "words": 60, "seconds": 30}],
        "today": "2026-12-11"})
    assert stats.status_code == 200
    assert stats.json()["words_per_minute"] == 120.0
