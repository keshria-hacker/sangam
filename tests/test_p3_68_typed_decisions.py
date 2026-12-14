"""Phase 3 batch P3-68 — typed decisions with calibrated abstention +
confidence-threshold routing (#84 imajev, pattern only).

1. Validation: probabilities sum to ~1 incl. unknown; out-of-range
   rejected; missing unknown_probability rejected; abstained + acted
   rejected; score shape validated.
2. Threshold routing: above acts; exactly at threshold acts; below
   routes; abstained routes even at high confidence.
3. ask_decision with a stub engine: acted / routed / abstained /
   engine-failure-abstains / require_answer="yes" semantics.
4. API (TestClient, real app + temp sqlite DB): engines status
   (local not-evaluated, provider unavailable without a model), ask
   with a stubbed engine (persisted + listed + calibration honest),
   threshold overrides, photo-vs-record match / mismatch / can't-tell,
   confirm → known outcome, local engine 422.
5. Loop gate (run_agent + stub provider adapter + stub decision
   engine): high-confidence safe acts with no approval step;
   low-confidence routes with the probabilities shown in the approval;
   abstention routes; default policy asks WITHOUT consulting (the
   policy ask wins, never overridden by a confidence).
6. Run-record: the decision step is recorded via append_step.
"""

from __future__ import annotations

import asyncio
import base64
import importlib
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import typed_decisions as td  # noqa: E402
from backend.api_routes import typed_decisions_routes  # noqa: E402,F401
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.models import User  # noqa: E402

USER = "p368_user"

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def _payload(question="Is it safe?", qtype="yes-no", answers=("yes", "no"),  # noqa: PLR0917 — test helper; the parameters are the payload's full shape
             probs=None, unknown=0.01, abstained=False,
             score_value=None, score_range=None):
    probs = probs if probs is not None else {"yes": 0.95, "no": 0.04}
    full = dict(probs)
    full["unknown"] = unknown
    return td.validate_decision_payload(
        question=question, question_type=qtype, allowed_answers=list(answers),
        probabilities=full, unknown_probability=unknown, abstained=abstained,
        score_value=score_value, score_range=score_range)


class _StubEngine:
    """A decision engine returning one canned validated payload."""

    def __init__(self, payload):
        self._payload = payload
        self.calls: list[dict] = []

    async def ask(self, **_kwargs):
        self.calls.append(_kwargs)
        return dict(self._payload)


class _FailingEngine:
    async def ask(self, **_kwargs):
        raise RuntimeError("engine exploded")


# ---------------------------------------------------------------------------
# (1) Validation
# ---------------------------------------------------------------------------


def test_valid_choice_payload_validates_and_confidence_excludes_unknown():
    payload = _payload(question="Which?", qtype="choice",
                       answers=("a", "b", "c"),
                       probs={"a": 0.5, "b": 0.3, "c": 0.19}, unknown=0.01)
    assert payload["confidence"] == pytest.approx(0.5)
    assert payload["unknown_probability"] == 0.01
    assert payload["abstained"] is False


def test_probability_sum_within_tolerance_accepted():
    # 0.995 sums within 0.01 of 1.0 — accepted, not rejected.
    payload = _payload(probs={"yes": 0.9, "no": 0.095}, unknown=0.0)
    assert payload["probabilities"]["yes"] == 0.9


def test_probability_sum_outside_tolerance_rejected():
    with pytest.raises(ValueError, match="sum to 1.0"):
        td.validate_decision_payload(
            question="Q?", question_type="yes-no",
            allowed_answers=["yes", "no"],
            probabilities={"yes": 0.8, "no": 0.1, "unknown": 0.01},
            unknown_probability=0.01, abstained=False)


def test_out_of_range_probability_rejected():
    for bad in (1.01, -0.01):
        with pytest.raises(ValueError, match="between 0 and 1"):
            td.validate_decision_payload(
                question="Q?", question_type="yes-no",
                allowed_answers=["yes", "no"],
                probabilities={"yes": bad, "no": 0.0, "unknown": 0.0},
                unknown_probability=0.0, abstained=False)


def test_missing_unknown_probability_rejected():
    with pytest.raises(ValueError, match="unknown_probability"):
        td.validate_decision_payload(
            question="Q?", question_type="yes-no",
            allowed_answers=["yes", "no"],
            probabilities={"yes": 0.5, "no": 0.49, "unknown": 0.01},
            unknown_probability=None, abstained=False)


def test_unknown_mismatch_rejected():
    with pytest.raises(ValueError, match="unknown_probability"):
        td.validate_decision_payload(
            question="Q?", question_type="yes-no",
            allowed_answers=["yes", "no"],
            probabilities={"yes": 0.5, "no": 0.49, "unknown": 0.01},
            unknown_probability=0.5, abstained=False)


def test_probabilities_must_cover_exactly_allowed_plus_unknown():
    with pytest.raises(ValueError, match="exactly the allowed answers"):
        td.validate_decision_payload(
            question="Q?", question_type="yes-no",
            allowed_answers=["yes", "no"],
            probabilities={"yes": 0.99, "unknown": 0.01},
            unknown_probability=0.01, abstained=False)
    with pytest.raises(ValueError, match="exactly the allowed answers"):
        td.validate_decision_payload(
            question="Q?", question_type="yes-no",
            allowed_answers=["yes", "no"],
            probabilities={"yes": 0.5, "no": 0.49, "maybe": 0.0,
                           "unknown": 0.01},
            unknown_probability=0.01, abstained=False)


def test_yes_no_allows_exactly_yes_no():
    with pytest.raises(ValueError, match='exactly \\["yes", "no"\\]'):
        _payload(answers=("yes", "maybe"))


def test_score_shape_validated():
    payload = _payload(question="Rate it", qtype="score",
                       answers=("1", "2", "3", "4", "5"),
                       probs={"1": 0.05, "2": 0.1, "3": 0.2, "4": 0.3,
                              "5": 0.34},
                       unknown=0.01, score_value=4.2, score_range=[1, 5])
    assert payload["score_value"] == 4.2
    assert payload["score_range"] == [1.0, 5.0]
    with pytest.raises(ValueError, match="score_range"):
        _payload(question="Rate it", qtype="score",
                 answers=("1", "2"), probs={"1": 0.5, "2": 0.49},
                 unknown=0.01, score_value=1.5, score_range=None)
    with pytest.raises(ValueError, match="inside score_range"):
        _payload(question="Rate it", qtype="score",
                 answers=("1", "2"), probs={"1": 0.5, "2": 0.49},
                 unknown=0.01, score_value=9.0, score_range=[1, 5])
    # An abstained score carries no score_value — nothing is invented.
    abstained = td.abstain_payload(
        question="Rate it", question_type="score",
        allowed_answers=["1", "2"], score_range=[1, 5])
    assert abstained["abstained"] is True
    assert abstained["score_value"] is None


def test_threshold_validation():
    assert td.validate_threshold(0.5) == 0.5
    assert td.validate_threshold(0.99) == 0.99
    assert td.validate_threshold(0.9) == 0.9
    for bad in (0.49, 1.0, 0.0, "high", True, None):
        with pytest.raises(ValueError, match="threshold"):
            td.validate_threshold(bad)


# ---------------------------------------------------------------------------
# (2) Threshold routing
# ---------------------------------------------------------------------------


def test_routing_above_threshold_acts():
    assert td.route_outcome(0.95, 0.90, False) == "acted"


def test_routing_exactly_at_threshold_acts():
    # The boundary is inclusive — pinned.
    assert td.route_outcome(0.90, 0.90, False) == "acted"


def test_routing_below_threshold_routes():
    assert td.route_outcome(0.89, 0.90, False) == "routed-to-human"


def test_routing_abstained_routes_even_at_high_confidence():
    assert td.route_outcome(0.99, 0.90, True) == "routed-to-human"


def test_abstain_payload_is_all_unknown():
    payload = td.abstain_payload(
        question="Q?", question_type="yes-no", allowed_answers=["yes", "no"])
    assert payload["abstained"] is True
    assert payload["unknown_probability"] == 1.0
    assert payload["probabilities"] == {"yes": 0.0, "no": 0.0, "unknown": 1.0}
    assert payload["confidence"] == 0.0


# ---------------------------------------------------------------------------
# (3) ask_decision with a stub engine (no DB — in-memory record)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ask_decision_high_confidence_acts():
    engine = _StubEngine(_payload(probs={"yes": 0.95, "no": 0.04}))
    record = await td.ask_decision(
        db=None, user_id="u1", question="Is it safe?",
        question_type="yes-no", allowed_answers=["yes", "no"],
        engine=engine, engine_name="provider")
    assert record["outcome"] == "acted"
    assert record["confidence"] == pytest.approx(0.95)
    assert record["threshold_applied"] == 0.90
    assert record["engine"] == "provider"
    assert record["id"].startswith("dec-")


@pytest.mark.asyncio
async def test_ask_decision_low_confidence_routes():
    engine = _StubEngine(_payload(probs={"yes": 0.5, "no": 0.4},
                                  unknown=0.1))
    record = await td.ask_decision(
        db=None, user_id="u1", question="Is it safe?",
        question_type="yes-no", allowed_answers=["yes", "no"],
        engine=engine, engine_name="provider")
    assert record["outcome"] == "routed-to-human"


@pytest.mark.asyncio
async def test_ask_decision_abstention_routes():
    engine = _StubEngine(td.abstain_payload(
        question="Is it safe?", question_type="yes-no",
        allowed_answers=["yes", "no"]))
    record = await td.ask_decision(
        db=None, user_id="u1", question="Is it safe?",
        question_type="yes-no", allowed_answers=["yes", "no"],
        engine=engine, engine_name="provider")
    assert record["outcome"] == "routed-to-human"
    assert record["abstained"] is True
    assert record["unknown_probability"] == 1.0


@pytest.mark.asyncio
async def test_ask_decision_engine_failure_abstains_never_guesses():
    record = await td.ask_decision(
        db=None, user_id="u1", question="Is it safe?",
        question_type="yes-no", allowed_answers=["yes", "no"],
        engine=_FailingEngine(), engine_name="provider")
    assert record["abstained"] is True
    assert record["unknown_probability"] == 1.0
    assert record["outcome"] == "routed-to-human"
    assert "engine exploded" in record["evidence"]["engine_note"]


@pytest.mark.asyncio
async def test_ask_decision_require_answer_no_routes_despite_confidence():
    # A confident "no, unsafe" still routes to the human — the human
    # can still approve; the gate can only skip asking on "yes".
    engine = _StubEngine(_payload(probs={"yes": 0.04, "no": 0.95}))
    record = await td.ask_decision(
        db=None, user_id="u1", question="Is it safe?",
        question_type="yes-no", allowed_answers=["yes", "no"],
        engine=engine, engine_name="provider", require_answer="yes")
    assert record["outcome"] == "routed-to-human"
    assert record["confidence"] == pytest.approx(0.95)


@pytest.mark.asyncio
async def test_consult_gate_passes_only_on_confident_safe():
    engine = _StubEngine(_payload(probs={"yes": 0.95, "no": 0.04}))
    record, gate = await td.consult_destructive_command_decision(
        db=None, user_id="u1", model_id="mock::x", command="rm -rf /tmp/x",
        rule_id="shell-guard/rm-scoped", reason="risky", engine=engine)
    assert record["outcome"] == "acted"
    assert gate.open is True
    assert gate.decided_by == "rule"
    assert gate.decision == "pass"


@pytest.mark.asyncio
async def test_consult_gate_blocks_on_low_confidence():
    engine = _StubEngine(_payload(probs={"yes": 0.5, "no": 0.4},
                                  unknown=0.1))
    record, gate = await td.consult_destructive_command_decision(
        db=None, user_id="u1", model_id="mock::x", command="rm -rf /tmp/x",
        rule_id="shell-guard/rm-scoped", reason="risky", engine=engine)
    assert record["outcome"] == "routed-to-human"
    assert gate.open is False
    assert gate.decision == "block"


@pytest.mark.asyncio
async def test_consult_gate_blocks_when_no_model_configured():
    # No engine injected and no model id: the provider engine has
    # nothing to ask, so it abstains — the gate never fails open.
    record, gate = await td.consult_destructive_command_decision(
        db=None, user_id="u1", model_id="", command="rm -rf /tmp/x",
        rule_id="shell-guard/rm-scoped", reason="risky")
    assert record["abstained"] is True
    assert gate.open is False


# ---------------------------------------------------------------------------
# (6) Run-record: the decision step is recorded
# ---------------------------------------------------------------------------


def test_decision_step_is_recorded_on_the_run_record():
    from backend.run_history import append_step

    steps: list[dict] = []
    append_step(steps, {"kind": "decision",
                        "content": "Typed decision dec-x: Q? — yes 0.95",
                        "tool_args": {"decision": {"id": "dec-x"}}})
    assert len(steps) == 1
    assert steps[0]["kind"] == "decision"
    assert steps[0]["tool_args"]["decision"]["id"] == "dec-x"


def test_calibration_summary_honest_with_no_known_outcomes():
    summary = td.calibration_summary([
        {"outcome": "acted", "abstained": False, "engine": "provider",
         "user_verdict": None},
        {"outcome": "routed-to-human", "abstained": True,
         "engine": "provider", "user_verdict": None},
    ])
    assert summary["total"] == 2
    assert summary["acted"] == 1
    assert summary["routed_to_human"] == 1
    assert summary["abstained"] == 1
    assert summary["known_outcomes"] == 0
    assert summary["accuracy_known"] is None
    assert "No measured outcomes yet" in summary["note"]


def test_calibration_summary_accuracy_only_over_known_outcomes():
    summary = td.calibration_summary([
        {"outcome": "acted", "abstained": False, "engine": "provider",
         "user_verdict": "correct"},
        {"outcome": "acted", "abstained": False, "engine": "provider",
         "user_verdict": "incorrect"},
        {"outcome": "acted", "abstained": False, "engine": "provider",
         "user_verdict": None},
    ])
    assert summary["known_outcomes"] == 2
    assert summary["accuracy_known"] == pytest.approx(0.5)
    assert "2 user-confirmed" in summary["note"]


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
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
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
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username=USER):
    async with AsyncSessionLocal() as db:
        row = (await db.execute(
            select(User).where(User.username == username)
        )).scalars().first()
        return row.id


def _stub_resolver(payload):
    """Monkeypatch target: _resolve_engine returns a stub engine."""
    async def _resolve(engine_name, db, user):
        return _StubEngine(payload), "provider"
    return _resolve


def test_engines_status_local_not_evaluated(env, monkeypatch):
    client = env["client"]
    headers = _auth_headers(client)
    r = client.get("/api/decisions/engines", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["local"]["status"] == "not-evaluated"
    assert "no local engine reachable" in body["local"]["reason"]
    assert body["local"]["reachable"] is False
    # No provider key is configured in the test env: honestly unavailable.
    assert body["provider"]["status"] == "unavailable"
    assert body["provider"]["model_id"] is None


def test_ask_without_a_model_is_503(env):
    client = env["client"]
    headers = _auth_headers(client)
    r = client.post("/api/decisions/ask", headers=headers, json={
        "question": "Is it safe?", "question_type": "yes-no",
        "allowed_answers": ["yes", "no"]})
    assert r.status_code == 503
    assert "No chat model" in r.json()["detail"]


def test_ask_with_stub_engine_persists_and_calibration_is_honest(
        env, monkeypatch):
    client = env["client"]
    headers = _auth_headers(client)
    monkeypatch.setattr(
        "backend.api_routes.typed_decisions_routes._resolve_engine",
        _stub_resolver(_payload(probs={"yes": 0.95, "no": 0.04})))
    r = client.post("/api/decisions/ask", headers=headers, json={
        "question": "Is it safe?", "question_type": "yes-no",
        "allowed_answers": ["yes", "no"]})
    assert r.status_code == 200, r.text
    record = r.json()
    assert record["outcome"] == "acted"
    assert record["confidence"] == pytest.approx(0.95)
    assert record["unknown_probability"] == pytest.approx(0.01)
    assert record["threshold_applied"] == 0.90
    assert record["engine"] == "provider"
    # Listed back.
    listed = client.get("/api/decisions", headers=headers).json()["decisions"]
    assert [d["id"] for d in listed] == [record["id"]]
    # Calibration: 1 decision, 0 known outcomes, no accuracy claimed.
    cal = client.get("/api/decisions/calibration", headers=headers).json()
    assert cal["total"] == 1
    assert cal["acted"] == 1
    assert cal["known_outcomes"] == 0
    assert cal["accuracy_known"] is None
    assert "No measured outcomes yet" in cal["note"]
    # The routed-to-human decision raised a notification (dedup
    # decision:{id}) — this one acted, so no decision_routed exists.
    notes = client.get("/api/notifications", headers=headers)
    assert notes.status_code == 200
    kinds = [n.get("kind") for n in notes.json().get("notifications", [])]
    assert "decision_routed" not in kinds


def test_ask_routed_decision_emits_notification(env, monkeypatch):
    client = env["client"]
    headers = _auth_headers(client)
    monkeypatch.setattr(
        "backend.api_routes.typed_decisions_routes._resolve_engine",
        _stub_resolver(_payload(probs={"yes": 0.5, "no": 0.4},
                                unknown=0.1)))
    r = client.post("/api/decisions/ask", headers=headers, json={
        "question": "Is it safe?", "question_type": "yes-no",
        "allowed_answers": ["yes", "no"]})
    assert r.status_code == 200, r.text
    record = r.json()
    assert record["outcome"] == "routed-to-human"
    notes = client.get("/api/notifications", headers=headers).json()
    kinds = [n.get("kind") for n in notes.get("notifications", [])]
    assert "decision_routed" in kinds


def test_ask_threshold_override_changes_routing(env, monkeypatch):
    client = env["client"]
    headers = _auth_headers(client)
    monkeypatch.setattr(
        "backend.api_routes.typed_decisions_routes._resolve_engine",
        _stub_resolver(_payload(probs={"yes": 0.85, "no": 0.14})))
    # Default 0.90: 0.85 routes.
    r = client.post("/api/decisions/ask", headers=headers, json={
        "question": "Is it safe?", "question_type": "yes-no",
        "allowed_answers": ["yes", "no"]})
    assert r.json()["outcome"] == "routed-to-human"
    # Override 0.80: the same confidence acts.
    r = client.post("/api/decisions/ask", headers=headers, json={
        "question": "Is it safe?", "question_type": "yes-no",
        "allowed_answers": ["yes", "no"], "threshold": 0.80})
    assert r.json()["outcome"] == "acted"
    assert r.json()["threshold_applied"] == 0.80
    # Out-of-range override is a 422, never a silent default.
    r = client.post("/api/decisions/ask", headers=headers, json={
        "question": "Is it safe?", "question_type": "yes-no",
        "allowed_answers": ["yes", "no"], "threshold": 0.40})
    assert r.status_code == 422


def test_ask_invalid_question_shape_is_422(env, monkeypatch):
    client = env["client"]
    headers = _auth_headers(client)
    monkeypatch.setattr(
        "backend.api_routes.typed_decisions_routes._resolve_engine",
        _stub_resolver(_payload()))
    # yes-no with a wrong allowed list.
    r = client.post("/api/decisions/ask", headers=headers, json={
        "question": "Is it safe?", "question_type": "yes-no",
        "allowed_answers": ["yes", "maybe"]})
    assert r.status_code == 422
    # Empty question.
    r = client.post("/api/decisions/ask", headers=headers, json={
        "question": "  ", "question_type": "choice",
        "allowed_answers": ["a", "b"]})
    assert r.status_code == 422


def test_ask_local_engine_refuses_not_evaluated(env):
    client = env["client"]
    headers = _auth_headers(client)
    r = client.post("/api/decisions/ask", headers=headers, json={
        "question": "Is it safe?", "question_type": "yes-no",
        "allowed_answers": ["yes", "no"], "engine": "local"})
    assert r.status_code == 422
    assert "not-evaluated" in r.json()["detail"] or \
        "no local engine reachable" in r.json()["detail"]


def test_photo_vs_record_match_mismatch_cant_tell(env, monkeypatch):
    client = env["client"]
    headers = _auth_headers(client)
    b64 = base64.b64encode(PNG_1PX).decode()
    body = {"reference_image_b64": b64, "target_image_b64": b64,
            "record_text": "red backpack"}

    # Match, high confidence → acted.
    monkeypatch.setattr(
        "backend.api_routes.typed_decisions_routes._resolve_engine",
        _stub_resolver(_payload(
            question="Do the images match?", qtype="choice",
            answers=("match", "mismatch"),
            probs={"match": 0.92, "mismatch": 0.05}, unknown=0.03)))
    r = client.post("/api/decisions/photo-vs-record", headers=headers,
                    json=body)
    assert r.status_code == 200, r.text
    assert r.json()["outcome"] == "acted"
    assert r.json()["question_type"] == "choice"
    assert r.json()["probabilities"]["match"] == pytest.approx(0.92)
    assert r.json()["unknown_probability"] == pytest.approx(0.03)

    # Mismatch, high confidence → acted (on "mismatch").
    monkeypatch.setattr(
        "backend.api_routes.typed_decisions_routes._resolve_engine",
        _stub_resolver(_payload(
            question="Do the images match?", qtype="choice",
            answers=("match", "mismatch"),
            probs={"match": 0.05, "mismatch": 0.92}, unknown=0.03)))
    r = client.post("/api/decisions/photo-vs-record", headers=headers,
                    json=body)
    assert r.json()["outcome"] == "acted"
    assert r.json()["probabilities"]["mismatch"] == pytest.approx(0.92)

    # Can't tell: abstained, unknown 1.0, routed — never guessed.
    monkeypatch.setattr(
        "backend.api_routes.typed_decisions_routes._resolve_engine",
        _stub_resolver(td.abstain_payload(
            question="Do the images match?", question_type="choice",
            allowed_answers=["match", "mismatch"])))
    r = client.post("/api/decisions/photo-vs-record", headers=headers,
                    json=body)
    assert r.status_code == 200, r.text
    assert r.json()["outcome"] == "routed-to-human"
    assert r.json()["abstained"] is True
    assert r.json()["unknown_probability"] == 1.0


def test_photo_vs_record_rejects_bad_base64(env):
    client = env["client"]
    headers = _auth_headers(client)
    r = client.post("/api/decisions/photo-vs-record", headers=headers,
                    json={"reference_image_b64": "!!!not-b64!!!",
                          "target_image_b64": base64.b64encode(PNG_1PX).decode()})
    assert r.status_code == 422


def test_confirm_makes_outcome_known_and_404s_unknown(env, monkeypatch):
    client = env["client"]
    headers = _auth_headers(client)
    monkeypatch.setattr(
        "backend.api_routes.typed_decisions_routes._resolve_engine",
        _stub_resolver(_payload(probs={"yes": 0.95, "no": 0.04})))
    record = client.post("/api/decisions/ask", headers=headers, json={
        "question": "Is it safe?", "question_type": "yes-no",
        "allowed_answers": ["yes", "no"]}).json()
    # Unknown id → 404.
    r = client.post("/api/decisions/dec-doesnotexist/confirm",
                    headers=headers, json={"verdict": "correct"})
    assert r.status_code == 404
    # Bad verdict → 422.
    r = client.post(f"/api/decisions/{record['id']}/confirm",
                    headers=headers, json={"verdict": "maybe"})
    assert r.status_code == 422
    # Confirm correct → known outcome; calibration now claims accuracy
    # over exactly the 1 confirmed decision.
    r = client.post(f"/api/decisions/{record['id']}/confirm",
                    headers=headers, json={"verdict": "correct"})
    assert r.status_code == 200, r.text
    assert r.json()["user_verdict"] == "correct"
    cal = client.get("/api/decisions/calibration", headers=headers).json()
    assert cal["known_outcomes"] == 1
    assert cal["correct"] == 1
    assert cal["accuracy_known"] == pytest.approx(1.0)


def test_settings_threshold_round_trips_and_validates(env):
    client = env["client"]
    headers = _auth_headers(client)
    r = client.put("/api/user/settings", headers=headers, json={
        "settings": {"decisionConfidenceThreshold": 0.85}})
    assert r.status_code == 200, r.text
    stored = client.get("/api/user/settings", headers=headers).json()["settings"]
    assert stored["decisionConfidenceThreshold"] == 0.85
    r = client.put("/api/user/settings", headers=headers, json={
        "settings": {"decisionConfidenceThreshold": 0.4}})
    assert r.status_code == 422
    r = client.put("/api/user/settings", headers=headers, json={
        "settings": {"decisionConfidenceThreshold": 1.5}})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_abstained_recorded_as_acted_is_rejected(env):
    client = env["client"]
    _auth_headers(client)
    uid = await _user_id()

    async def _attempt():
        async with AsyncSessionLocal() as db:
            return await td.record_decision(
                db, user_id=uid,
                payload=td.abstain_payload(
                    question="Q?", question_type="yes-no",
                    allowed_answers=["yes", "no"]),
                threshold=0.9, engine="provider", outcome="acted")
    with pytest.raises(ValueError, match="never be recorded as acted"):
        await _attempt()


# ---------------------------------------------------------------------------
# (5) Loop gate — run_agent + stub provider adapter + stub decision engine
# ---------------------------------------------------------------------------


def _quiet_loop(monkeypatch):
    def _no_instincts(*_args, **_kwargs):
        return []
    monkeypatch.setattr(
        "backend.instincts.get_relevant_instincts", _no_instincts)


class _StubAdapter:
    """Provider adapter: first call runs rm, second call answers."""

    def __init__(self, command: str):
        self.command = command
        self.calls = 0

    async def complete_with_tools(self, _model_id, _messages, _tools):
        self.calls += 1
        if self.calls == 1:
            return SimpleNamespace(choices=[SimpleNamespace(
                message=SimpleNamespace(
                    content="",
                    tool_calls=[SimpleNamespace(
                        id="call-1",
                        function=SimpleNamespace(
                            name="run_bash",
                            arguments=json.dumps(
                                {"command": self.command})))],
                ),
                finish_reason="tool_calls")], usage=None)
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content="done", tool_calls=[]),
            finish_reason="stop")], usage=None)


@pytest.mark.asyncio
async def test_gate_high_confidence_safe_acts_without_approval(
        monkeypatch, tmp_path):
    _quiet_loop(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root",
                        lambda: tmp_path)
    (tmp_path / "doomed").write_text("x", encoding="utf-8")
    import backend.code_agent as ca

    engine = _StubEngine(_payload(probs={"yes": 0.95, "no": 0.04}))
    steps = [s async for s in ca.run_agent(
        "Delete the doomed file.", "mock::smoke-test", db=None,
        tool_names=["run_bash"], max_iterations=5,
        approval_policy="automatic", decision_engine=engine,
        provider_adapter=_StubAdapter("rm -rf doomed"))]
    kinds = [s.kind for s in steps]
    assert "decision" in kinds
    assert "approval_needed" not in kinds
    assert not any(s.kind == "error" for s in steps)
    decision = next(s for s in steps if s.kind == "decision")
    assert decision.tool_args["decision"]["outcome"] == "acted"
    assert "yes 0.95" in decision.content
    assert not (tmp_path / "doomed").exists()


@pytest.mark.asyncio
async def test_gate_low_confidence_routes_with_probabilities_in_approval(
        monkeypatch, tmp_path):
    _quiet_loop(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root",
                        lambda: tmp_path)
    (tmp_path / "doomed").write_text("x", encoding="utf-8")
    import backend.code_agent as ca

    engine = _StubEngine(_payload(probs={"yes": 0.5, "no": 0.4},
                                  unknown=0.1))
    steps = []

    async def collect():
        async for step in ca.run_agent(
                "Delete the doomed file.", "mock::smoke-test", db=None,
                tool_names=["run_bash"], max_iterations=5,
                approval_policy="automatic", decision_engine=engine,
                provider_adapter=_StubAdapter("rm -rf doomed")):
            steps.append(step)
            if step.kind == "approval_needed":
                assert ca.resolve_approval(step.approval_id, True,
                                           owner_id=None)

    await collect()
    kinds = [s.kind for s in steps]
    assert "decision" in kinds
    assert "approval_needed" in kinds
    approval = next(s for s in steps if s.kind == "approval_needed")
    # The approval path reads the decision record: probabilities shown.
    assert "yes 0.50" in approval.content
    assert "no 0.40" in approval.content
    assert "unknown 0.10" in approval.content
    assert "routed-to-human" in approval.content
    assert not (tmp_path / "doomed").exists()  # ran after human approval
    assert not any(s.kind == "error" for s in steps)


@pytest.mark.asyncio
async def test_gate_abstention_routes(monkeypatch, tmp_path):
    _quiet_loop(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root",
                        lambda: tmp_path)
    (tmp_path / "doomed").write_text("x", encoding="utf-8")
    import backend.code_agent as ca

    engine = _StubEngine(td.abstain_payload(
        question="Is it safe?", question_type="yes-no",
        allowed_answers=["yes", "no"]))
    steps = []

    async def collect():
        async for step in ca.run_agent(
                "Delete the doomed file.", "mock::smoke-test", db=None,
                tool_names=["run_bash"], max_iterations=5,
                approval_policy="automatic", decision_engine=engine,
                provider_adapter=_StubAdapter("rm -rf doomed")):
            steps.append(step)
            if step.kind == "approval_needed":
                assert ca.resolve_approval(step.approval_id, False,
                                           owner_id=None)

    await collect()
    kinds = [s.kind for s in steps]
    assert "decision" in kinds
    assert "approval_needed" in kinds
    approval = next(s for s in steps if s.kind == "approval_needed")
    assert "abstained" in approval.content
    # Denied by the human: the file survives.
    assert (tmp_path / "doomed").exists()


@pytest.mark.asyncio
async def test_gate_not_consulted_when_policy_itself_asks(
        monkeypatch, tmp_path):
    # Default policy: run_bash is ask-tier in the matrix, so the loop
    # asks WITHOUT consulting a typed decision — a policy ask is never
    # overridden by a model confidence (D-P68-7).
    _quiet_loop(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root",
                        lambda: tmp_path)
    (tmp_path / "doomed").write_text("x", encoding="utf-8")
    import backend.code_agent as ca

    engine = _StubEngine(_payload(probs={"yes": 0.99, "no": 0.0},
                                  unknown=0.01))
    steps = []

    async def collect():
        async for step in ca.run_agent(
                "Delete the doomed file.", "mock::smoke-test", db=None,
                tool_names=["run_bash"], max_iterations=5,
                decision_engine=engine,
                provider_adapter=_StubAdapter("rm -rf doomed")):
            steps.append(step)
            if step.kind == "approval_needed":
                assert ca.resolve_approval(step.approval_id, False,
                                           owner_id=None)

    await collect()
    kinds = [s.kind for s in steps]
    assert "decision" not in kinds
    assert "approval_needed" in kinds
    assert engine.calls == []  # the engine was never even asked
    assert (tmp_path / "doomed").exists()
