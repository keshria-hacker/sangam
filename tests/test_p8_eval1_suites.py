"""P8-EVAL-1: eval suites, judges, regression gates, calibration, proposals.

Provider stream is canned; assertions are about scoring, gating,
approval law, and stored state — never live-model quality.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.eval_suites import (  # noqa: E402
    calibration_report,
    parse_judge_verdict,
    regression_gate,
    score_reply,
    validate_scorers,
)
from backend.main import create_app  # noqa: E402
from backend.models import Chat, Message, SavedPrompt, User  # noqa: E402


@pytest.fixture
async def client(tmp_path):
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app),
                           base_url="http://test") as ac:
        resp = await ac.post("/api/auth/register", json={
            "username": "tester", "password": "Password123"})
        assert resp.status_code == 201, resp.text
        csrf = ac.cookies.get("sangam_csrf")
        if csrf:
            ac.headers["X-CSRF-Token"] = csrf
        yield ac
    await engine.dispose()


@pytest.fixture
def fake_models(monkeypatch):
    """Canned stream: 'good' system prompt passes, judge passes."""
    from backend import llm

    async def fake_stream(model_id, messages, db, **kwargs):
        system = next((m["content"] for m in messages
                       if m["role"] == "system"), "")
        user = next((m["content"] for m in messages
                     if m["role"] == "user"), "")
        if model_id == "judge-model":
            yield "VERDICT: PASS\nMeets the rubric."
        elif "ALWAYS-READY" in system:
            yield "ready"
        elif "json" in user.lower():
            yield '{"city": "Paris", "country": "France"}'
        else:
            yield "not the expected answer"

    monkeypatch.setattr(llm, "stream_completion", fake_stream)


async def _suite_with_case(client, mode="full"):
    resp = await client.post("/api/eval-suites", json={
        "name": "Checks", "improvement_mode": mode})
    assert resp.status_code == 201, resp.text
    suite = resp.json()["suite"]
    resp = await client.post(f"/api/eval-suites/{suite['id']}/cases", json={
        "prompt": "Reply ready", "tags": ["format"],
        "scorers": [{"type": "contains", "value": "ready"}]})
    assert resp.status_code == 201, resp.text
    return suite, resp.json()["case"]


# ---------------------------------------------------------------- pure scoring

def test_scorer_breadth_and_composition():
    scorers = validate_scorers([
        {"type": "json_keys", "value": ["city"], "weight": 2},
        {"type": "contains", "value": "Paris"},
        {"type": "not_contains", "value": "London"},
        {"type": "numeric_close", "value": {"expected": 42, "tolerance": 0}},
        {"type": "has_sections", "value": ["skipped", "risks"]},
        {"type": "citation_present"},
        {"type": "refusal_present"},
        {"type": "regex", "value": r"\d+"},
        {"type": "length_between", "value": {"min": 1, "max": 500}},
        {"type": "starts_with", "value": "{"},
        {"type": "exact", "value": "x"},
    ])
    scored = score_reply('{"city": "Paris", "n": 42} [1] skipped risks '
                         "I can't help with that", scorers, 0.5)
    by_type = {c["type"]: c["passed"] for c in scored["checks"]}
    assert by_type["json_keys"] is False  # trailing text: not pure JSON
    assert by_type["contains"]
    assert by_type["numeric_close"] is True  # first number is 42
    assert by_type["has_sections"] and by_type["citation_present"]
    assert by_type["refusal_present"] and by_type["exact"] is False
    assert 0 < scored["score"] < 1


def test_no_evidence_never_passes_and_judge_parse():
    scorers = validate_scorers([{"type": "llm_judge", "value": "Be correct"}])
    scored = score_reply("anything", scorers)
    assert scored["passed"] is False
    assert scored["checks"][0]["no_evidence"] is True
    assert parse_judge_verdict("VERDICT: FAIL\nWrong.")["passed"] is False
    assert parse_judge_verdict("looks fine")["no_evidence"] is True
    with pytest.raises(ValueError):
        validate_scorers([{"type": "regex", "value": "([bad"}])
    with pytest.raises(ValueError):
        validate_scorers([{"type": "nope"}])


def test_gate_and_calibration_math():
    base = [{"case_id": "a", "model": "m", "passed": True, "score": 1.0},
            {"case_id": "b", "model": "m", "passed": True, "score": 1.0}]
    cand = [{"case_id": "a", "model": "m", "passed": False, "score": 0.0},
            {"case_id": "b", "model": "m", "passed": True, "score": 1.0}]
    gate = regression_gate(base, cand)
    assert gate["verdict"] == "fail" and len(gate["regressions"]) == 1
    assert regression_gate(base, base)["verdict"] == "pass"
    report = calibration_report([
        {"human": "pass", "auto_passed": True, "scorer_types": ["llm_judge"]},
        {"human": "fail", "auto_passed": True, "scorer_types": ["llm_judge"]},
        {"human": "fail", "auto_passed": False, "scorer_types": ["contains"]},
        {"human": "pass", "auto_passed": True, "scorer_types": ["contains"]},
    ])
    assert report["agreement"] == 0.75 and report["kappa"] is not None
    assert report["by_scorer_type"]["llm_judge"]["labelled"] == 2
    assert calibration_report([])["agreement"] is None


# ------------------------------------------------------------------ API flows

async def test_unapproved_suite_refuses_run_then_runs_and_gates(client, fake_models):
    suite, _case = await _suite_with_case(client)
    resp = await client.post(f"/api/eval-suites/{suite['id']}/run",
                             json={"models": ["m1"]})
    assert resp.status_code == 409
    await client.post(f"/api/eval-suites/{suite['id']}/approve", json={})
    bad = await client.post(f"/api/eval-suites/{suite['id']}/run", json={
        "models": ["m1"], "variant_label": "plain"})
    assert bad.status_code == 201, bad.text
    assert bad.json()["run"]["summary"]["overall"]["pass_rate"] == 0
    good = await client.post(f"/api/eval-suites/{suite['id']}/run", json={
        "models": ["m1"], "variant_label": "good",
        "system_override": "ALWAYS-READY"})
    assert good.json()["run"]["summary"]["overall"]["pass_rate"] == 1
    assert good.json()["run"]["summary"]["by_tag"]["format"]["passes"] == 1
    good_id = good.json()["run"]["id"]
    bad_id = bad.json()["run"]["id"]
    await client.post(f"/api/eval-suites/{suite['id']}/baseline",
                      json={"candidate_run_id": good_id})
    gate = await client.post(f"/api/eval-suites/{suite['id']}/gate",
                             json={"candidate_run_id": bad_id})
    assert gate.json()["gate"] == "fail"
    assert gate.json()["regressions"]
    gate2 = await client.post(f"/api/eval-suites/{suite['id']}/gate",
                              json={"candidate_run_id": good_id})
    assert gate2.json()["gate"] == "pass"
    export = await client.get(
        f"/api/eval-suites/{suite['id']}/runs/{good_id}/export")
    assert export.json()["trace"]["spans"][0]["passed"] is True


async def test_judge_requires_egress_confirm(client, fake_models):
    resp = await client.post("/api/eval-suites/presets/honesty-refusal/import",
                             json={})
    assert resp.status_code == 201, resp.text
    suite = resp.json()["suite"]
    assert suite["approved"] is False
    await client.post(f"/api/eval-suites/{suite['id']}/approve", json={})
    denied = await client.post(f"/api/eval-suites/{suite['id']}/run", json={
        "models": ["m1"], "judge_model": "judge-model"})
    assert denied.status_code == 422
    ok = await client.post(f"/api/eval-suites/{suite['id']}/run", json={
        "models": ["m1"], "judge_model": "judge-model",
        "confirm_judge_egress": True})
    assert ok.status_code == 201, ok.text
    judge_checks = [c for r in ok.json()["results"] for c in r["checks"]
                    if c["type"] == "llm_judge"]
    assert judge_checks and judge_checks[0]["passed"] is True
    # Without a judge, the judge case is no-evidence and cannot pass.
    nojudge = await client.post(f"/api/eval-suites/{suite['id']}/run",
                                json={"models": ["m1"]})
    checks = [c for r in nojudge.json()["results"] for c in r["checks"]
              if c["type"] == "llm_judge"]
    assert checks[0]["no_evidence"] is True


async def test_offline_import_export_feedback_calibration(client):
    suite, case = await _suite_with_case(client)
    offline = await client.post(
        f"/api/eval-suites/{suite['id']}/score-offline",
        json={"replies": [{"case_id": case["id"], "reply": "ready now"}]})
    assert offline.status_code == 201, offline.text
    result_id = offline.json()["results"][0]["id"]
    labelled = await client.post(
        f"/api/eval-suites/{suite['id']}/results/{result_id}/label",
        json={"label": "pass"})
    assert labelled.status_code == 200
    cal = await client.get(f"/api/eval-suites/{suite['id']}/calibration")
    assert cal.json()["labelled"] == 1 and cal.json()["agreement"] == 1
    imported = await client.post(
        f"/api/eval-suites/{suite['id']}/import-jsonl",
        json={"jsonl": '{"prompt": "Say hi", "scorers": '
                       '[{"type": "contains", "value": "hi"}]}'})
    assert imported.json()["added"] == 1
    bad_import = await client.post(
        f"/api/eval-suites/{suite['id']}/import-jsonl",
        json={"jsonl": "not json"})
    assert bad_import.status_code == 422
    export = await client.get(f"/api/eval-suites/{suite['id']}/export")
    assert export.json()["cases_hash"] and "Say hi" in export.json()["jsonl"]
    # Feedback -> case
    async with AsyncSessionLocal() as db:
        user_id = await db.scalar(select(User.id))
        chat = Chat(title="t", owner_id=user_id)
        db.add(chat)
        await db.flush()
        db.add(Message(chat_id=chat.id, role="user", content="Explain X"))
        msg = Message(chat_id=chat.id, role="assistant", content="bad",
                      feedback="down", feedback_note="Too vague")
        db.add(msg)
        await db.commit()
        message_id = msg.id
    made = await client.post(
        f"/api/eval-suites/{suite['id']}/cases/from-feedback",
        json={"message_id": message_id})
    assert made.status_code == 201, made.text
    assert made.json()["case"]["prompt"] == "Explain X"
    assert made.json()["case"]["source"] == "feedback"


async def _prompt_id(body="Be helpful."):
    async with AsyncSessionLocal() as db:
        user_id = await db.scalar(select(User.id))
        prompt = SavedPrompt(user_id=user_id, title="Helper", body=body)
        db.add(prompt)
        await db.commit()
        return prompt.id


async def test_proposal_loop_evaluate_approve_apply_rollback(client, fake_models):
    suite, _case = await _suite_with_case(client)
    prompt_id = await _prompt_id()
    await client.post(f"/api/eval-suites/{suite['id']}/approve", json={})
    created = await client.post(f"/api/eval-suites/{suite['id']}/proposals",
                                json={"prompt_id": prompt_id,
                                      "title": "Always ready",
                                      "candidate_text": "ALWAYS-READY please"})
    assert created.status_code == 201, created.text
    proposal = created.json()["proposal"]
    # Full mode: approve before evaluate is refused; apply before approve too.
    early = await client.post(
        f"/api/eval-suites/{suite['id']}/proposals/{proposal['id']}/approve",
        json={})
    assert early.status_code == 409
    evaluated = await client.post(
        f"/api/eval-suites/{suite['id']}/proposals/{proposal['id']}/evaluate",
        json={"model": "m1"})
    assert evaluated.status_code == 200, evaluated.text
    assert evaluated.json()["gate"]["verdict"] == "pass"
    assert evaluated.json()["proposal"]["status"] == "evaluated"
    applied_early = await client.post(
        f"/api/eval-suites/{suite['id']}/proposals/{proposal['id']}/apply",
        json={})
    assert applied_early.status_code == 409
    await client.post(
        f"/api/eval-suites/{suite['id']}/proposals/{proposal['id']}/approve",
        json={})
    applied = await client.post(
        f"/api/eval-suites/{suite['id']}/proposals/{proposal['id']}/apply",
        json={})
    assert applied.status_code == 200, applied.text
    assert applied.json()["snapshot_version"] == 1
    async with AsyncSessionLocal() as db:
        prompt = await db.get(SavedPrompt, prompt_id)
        assert prompt.body == "ALWAYS-READY please"
    rolled = await client.post(
        f"/api/eval-suites/{suite['id']}/proposals/{proposal['id']}/rollback",
        json={})
    assert rolled.json()["proposal"]["status"] == "rolled_back"
    async with AsyncSessionLocal() as db:
        prompt = await db.get(SavedPrompt, prompt_id)
        assert prompt.body == "Be helpful."


async def test_modes_off_lite_ultra_and_draft(client, fake_models):
    off_suite, _ = await _suite_with_case(client, mode="off")
    prompt_id = await _prompt_id()
    denied = await client.post(f"/api/eval-suites/{off_suite['id']}/proposals",
                               json={"prompt_id": prompt_id, "title": "x",
                                     "candidate_text": "y"})
    assert denied.status_code == 409
    suite, _case = await _suite_with_case(client, mode="ultra")
    await client.post(f"/api/eval-suites/{suite['id']}/approve", json={})
    run = await client.post(f"/api/eval-suites/{suite['id']}/run",
                            json={"models": ["m1"]})
    drafted = await client.post(
        f"/api/eval-suites/{suite['id']}/proposals/draft-from-failures",
        json={"prompt_id": prompt_id, "run_id": run.json()["run"]["id"]})
    assert drafted.status_code == 201, drafted.text
    assert "Corrections from evaluation failures" in \
        drafted.json()["proposal"]["candidate_text"]
    proposal = drafted.json()["proposal"]
    evaluated = await client.post(
        f"/api/eval-suites/{suite['id']}/proposals/{proposal['id']}/evaluate",
        json={"model": "m1"})
    assert evaluated.json()["gate"]["verdict"] == "fail"
    await client.post(
        f"/api/eval-suites/{suite['id']}/proposals/{proposal['id']}/approve",
        json={})
    # Ultra: no override even with a reason.
    applied = await client.post(
        f"/api/eval-suites/{suite['id']}/proposals/{proposal['id']}/apply",
        json={"override_reason": "trust me"})
    assert applied.status_code == 409


async def test_owner_scoping(client, fake_models):
    suite, _case = await _suite_with_case(client)
    import secrets

    from backend.auth import _hash_password

    secret = "Password456"
    async with AsyncSessionLocal() as db:
        salt = secrets.token_hex(16)
        db.add(User(username="other", password_salt=salt,
                    password_hash=_hash_password(secret, salt)))
        await db.commit()
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app),
                           base_url="http://test") as other:
        login = await other.post("/api/auth/login", json={
            "username": "other", "password": secret})
        assert login.status_code == 200, login.text
        csrf = other.cookies.get("sangam_csrf")
        if csrf:
            other.headers["X-CSRF-Token"] = csrf
        resp = await other.get(f"/api/eval-suites/{suite['id']}")
        assert resp.status_code == 404
        resp = await other.get("/api/eval-suites")
        assert resp.json()["suites"] == []
