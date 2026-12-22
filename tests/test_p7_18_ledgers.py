"""P7-18: Proof Ledger, Egress Ledger, calibrated abstention extended,
closed self-improvement loop (clean subset)."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

MOCK = "mock::smoke-test"


def _api_client(tmp_path, monkeypatch):
    import backend.ledgers  # noqa: F401 — registers tables
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p718.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _auth_other(client, username):
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed())
    return _auth(client, username)


def _seed_message(client, headers, *, citations, generation=None,
                  content="The capital is Paris [1]. Water is wet and "
                          "the sky appears blue on clear days."):
    """Create a chat + assistant message with persisted evidence."""
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Message

    async def seed():
        # Resolve the owner id through the API-shaped row: register
        # created exactly one user per fresh DB in these tests.
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.scalars(select(User))).first()
            chat = Chat(title="ledger", model=MOCK, owner_id=user.id)
            db.add(chat)
            await db.flush()
            msg = Message(
                chat_id=chat.id, role="assistant", content=content,
                model=MOCK, citations_json=json.dumps(citations),
                tool_calls_json=json.dumps(
                    [{"name": "web_search", "status": "done"}]),
                generation_json=json.dumps(generation or {
                    "routing": {"rule": "default"},
                    "citation_grounding": {"passed": True},
                    "usage": {"input_tokens": 10, "output_tokens": 5}}),
                feedback="up")
            db.add(msg)
            await db.commit()
            return chat.id, msg.id

    return asyncio.run(seed())


# ------------------------------------------------------------------- units
def test_claim_matching_and_proof_ledger():
    from backend.ledgers import (
        audit_bundle_markdown,
        build_proof_ledger,
        bundle_hash,
        split_claims,
    )

    claims = split_claims(
        "The capital of France is Paris [1]. "
        "Unrelated assertion about quantum tunnelling rates here.")
    assert len(claims) == 2
    ledger = build_proof_ledger(
        subject={"kind": "message", "id": "m1"},
        content="The capital of France is Paris [1]. "
                "Unrelated assertion about quantum tunnelling rates here.",
        model=MOCK,
        citations=[
            {"title": "Paris", "url": "https://example.com/paris",
             "source_type": "web", "text": "Paris is the capital city."},
            {"title": "Saved memory", "source_type": "memory",
             "source_id": "mem:1", "reason": "Recalled memory"},
        ],
        tool_calls=[{"name": "web_search", "status": "done"}],
        generation={"routing": {"rule": "cheap"},
                    "citation_grounding": {"passed": False}},
        feedback="down")
    assert ledger["claim_summary"]["supported"] == 1
    assert ledger["claim_summary"]["unsupported"] == 1
    assert ledger["memories_recalled"] == 1
    assert ledger["routing"] == {"rule": "cheap"}
    assert {v["check"] for v in ledger["verdicts"]} == {
        "citation_grounding", "user_feedback"}
    assert ledger["integrity_sha256"] == bundle_hash(ledger)
    md = audit_bundle_markdown(ledger)
    assert "Proof Ledger" in md and ledger["integrity_sha256"] in md
    assert "lexically" in ledger["method_note"]


def test_egress_classification_and_preflight():
    from backend.ledgers import (
        NETWORK_USES,
        classify_host,
        classify_provider,
        preflight_egress,
    )

    assert classify_host("localhost") == "local"
    assert classify_host("192.168.1.20") == "lan"
    assert classify_host("api.openai.com") == "remote"
    assert classify_host("") == "unknown"
    assert classify_provider("ollama")["locality"] == "local"
    assert classify_provider("openai")["host"] == "api.openai.com"
    assert classify_provider("nope-unknown")["locality"] == "unknown"

    ids = {u["id"] for u in NETWORK_USES}
    assert {"model_provider", "web_search", "email", "notify_channels",
            "lan_access", "gateway_inbound"} <= ids
    for use in NETWORK_USES:
        assert all(use[k] for k in
                   ("label", "when", "what_leaves", "destination", "control"))

    remote = preflight_egress(
        model="openai::gpt-4o-mini", prompt_chars=120,
        history_messages=4, include_memory=True, memory_count=3,
        document_count=2, document_bytes=900, web_search=True)
    assert remote["leaves_machine"] is True
    assert remote["items"][0]["categories"]["memories"]["count"] == 3
    assert any("memories" in w for w in remote["warnings"])
    local = preflight_egress(model="ollama::llama3", prompt_chars=10)
    assert local["leaves_machine"] is False


def test_gates_and_calibration():
    from backend.ledgers import (
        calibration_report,
        memory_write_gate,
        rag_gate,
    )

    assert rag_gate(grade="strong", top_score=0.8, answered=True,
                    explicit=False)["acted"] is True
    weak = rag_gate(grade="weak", top_score=0.1, answered=False,
                    explicit=False)
    assert weak["acted"] is False and "abstain" in weak["reason"]
    assert rag_gate(grade="weak", top_score=0.1, answered=True,
                    explicit=True)["acted"] is True
    assert memory_write_gate(importance=0.55)["acted"] is True
    assert memory_write_gate(importance=0.4)["acted"] is False
    assert memory_write_gate(importance=0.6, threshold=0.7)["acted"] is False

    empty = calibration_report([])
    assert empty["measured"] is False
    assert empty["overall"]["brier"] is None
    assert "not calibration" in empty["note"]

    decisions = [
        {"gate": "rag", "acted": True, "confidence": 0.9,
         "outcome": "correct"},
        {"gate": "rag", "acted": True, "confidence": 0.8,
         "outcome": "incorrect"},
        {"gate": "memory_write", "acted": False, "confidence": 0.2,
         "outcome": "correct"},
        {"gate": "memory_write", "acted": True, "confidence": 0.7,
         "outcome": None},
    ]
    report = calibration_report(decisions)
    assert report["measured"] is True
    assert report["overall"]["judged"] == 3
    assert report["overall"]["accuracy_when_acted"] == 0.5
    assert report["overall"]["abstention_rate"] == 0.25
    assert 0 <= report["overall"]["brier"] <= 1
    assert report["by_gate"]["rag"]["judged"] == 2


def test_mining_and_eval():
    from backend.ledgers import evaluate_proposal, mine_proposals

    assert mine_proposals([], {}) == []
    decisions = (
        [{"gate": "memory_write", "acted": True, "confidence": c,
          "outcome": "incorrect"} for c in (0.56, 0.58, 0.60)]
        + [{"gate": "memory_write", "acted": True, "confidence": 0.9,
            "outcome": "correct"}])
    proposals = mine_proposals(decisions, {"memory_write_threshold": 0.55})
    assert len(proposals) == 1
    proposal = proposals[0]
    assert proposal["change"]["to"] > 0.60
    assert proposal["eval_result"]["passes"] is True
    assert proposal["eval_result"]["after"]["score"] == 1.0
    # A threshold move that does not beat the old one fails the eval.
    bad = evaluate_proposal({"from": 0.55, "to": 0.95},
                            [{"confidence": 0.9, "outcome": "correct"}])
    assert bad["passes"] is False


# --------------------------------------------------------------------- api
def test_proof_egress_abstention_api(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "ledger-owner")
    _chat_id, message_id = _seed_message(client, headers, citations=[
        {"title": "Paris", "url": "https://example.com/paris",
         "source_type": "web", "text": "Paris is the capital."},
        {"title": "Preference", "source_type": "memory",
         "source_id": "mem:9", "reason": "Recalled memory"},
    ])

    r = client.get(f"/api/ledgers/proof/message/{message_id}",
                   headers=headers)
    assert r.status_code == 200, r.text
    ledger = r.json()
    assert ledger["subject"]["id"] == message_id
    assert ledger["memories_recalled"] == 1
    assert ledger["tools"][0]["name"] == "web_search"
    assert ledger["integrity_sha256"]

    r = client.get(f"/api/ledgers/proof/message/{message_id}/export",
                   headers=headers)
    assert r.status_code == 200
    assert r.json()["audit_bundle"]["subject"]["id"] == message_id
    r = client.get(
        f"/api/ledgers/proof/message/{message_id}/export?format=md",
        headers=headers)
    assert "Proof Ledger" in r.text
    assert client.get(
        f"/api/ledgers/proof/message/{message_id}/export?format=pdf",
        headers=headers).status_code == 422
    assert client.get("/api/ledgers/proof/message/nope",
                      headers=headers).status_code == 404
    assert client.get("/api/ledgers/proof/run/nope",
                      headers=headers).status_code == 404

    catalogue = client.get("/api/ledgers/egress/catalogue",
                           headers=headers).json()
    assert len(catalogue["network_uses"]) >= 12
    pre = client.post("/api/ledgers/egress/preflight", headers=headers,
                      json={"model": "openai::gpt-4o-mini",
                            "prompt_chars": 50, "include_memory": True,
                            "memory_count": 2}).json()
    assert pre["leaves_machine"] is True
    summary = client.get("/api/ledgers/egress/summary",
                         headers=headers).json()
    assert summary["events"] == 0 and "Metadata only" in summary["note"]

    check = client.post("/api/ledgers/abstention/check", headers=headers,
                        json={"gate": "rag", "grade": "weak",
                              "top_score": 0.1, "answered": False}).json()
    assert check["acted"] is False
    assert client.post("/api/ledgers/abstention/check", headers=headers,
                       json={"gate": "routing"}).status_code == 422
    calibration = client.get("/api/ledgers/abstention/calibration",
                             headers=headers).json()
    assert calibration["measured"] is False
    assert calibration["thresholds"]["memory_write"] == 0.55


def test_chat_turn_records_egress_and_proof(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "ledger-chat")
    resp = client.post("/api/chat/stream", headers=headers, json={
        "model": MOCK,
        "messages": [{"role": "user", "content": "Hello ledger"}],
    })
    assert resp.status_code == 200, resp.text

    events = client.get("/api/ledgers/egress/events",
                        headers=headers).json()["events"]
    assert len(events) == 1, events
    event = events[0]
    assert event["destination_kind"] == "provider"
    assert event["locality"] == "local"  # mock provider stays local
    assert event["leaves_machine"] is False
    assert event["categories"]["prompt"]["count"] == 1
    assert event["bytes_approx"] > 0
    # Metadata only: the prompt text itself is nowhere in the record.
    assert "Hello ledger" not in json.dumps(event)

    summary = client.get("/api/ledgers/egress/summary",
                         headers=headers).json()
    assert summary["events"] == 1
    assert summary["leaving_machine_events"] == 0

    proof = client.get(
        f"/api/ledgers/proof/message/{event['run_ref']}",
        headers=headers).json()
    assert proof["egress"][0]["id"] == event["id"]
    assert proof["model"] == MOCK


def test_improvement_lifecycle_and_owner_scope(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "ledger-improve")
    other = _auth_other(client, "ledger-other")
    # The session cookie wins over the bearer header; clear it so each
    # request's Authorization header decides the account.
    client.cookies.clear()

    # Seed judged decisions: 3 incorrect memory writes + 1 correct.
    from backend.database import AsyncSessionLocal
    from backend.ledgers import AbstentionDecision
    from backend.models import User
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(
                User.username == "ledger-improve"))
            for i, (conf, outcome) in enumerate(
                    [(0.56, "incorrect"), (0.58, "incorrect"),
                     (0.60, "incorrect"), (0.92, "correct")]):
                db.add(AbstentionDecision(
                    id=f"dec{i}", user_id=user.id, gate="memory_write",
                    subject_ref="chat1", confidence=conf, threshold=0.55,
                    acted=True, reason="seeded", outcome=outcome))
            await db.commit()

    asyncio.run(seed())

    calibration = client.get("/api/ledgers/abstention/calibration",
                             headers=headers).json()
    assert calibration["measured"] is True
    assert calibration["overall"]["accuracy_when_acted"] == 0.25

    mined = client.post("/api/ledgers/improvement/mine",
                        headers=headers).json()
    assert len(mined["proposals"]) == 1, mined
    proposal = mined["proposals"][0]
    assert proposal["status"] == "proposed"
    assert proposal["eval_result"]["passes"] is True
    pid = proposal["id"]

    # Owner scope: the other account sees nothing and can do nothing.
    assert client.get("/api/ledgers/improvement/proposals",
                      headers=other).json()["proposals"] == []
    assert client.post(f"/api/ledgers/improvement/proposals/{pid}/approve",
                       headers=other).status_code == 404
    assert client.get("/api/ledgers/abstention/decisions",
                      headers=other).json()["decisions"] == []

    # Apply before approval is refused; approval then apply works and
    # the gate threshold actually moves.
    assert client.post(f"/api/ledgers/improvement/proposals/{pid}/apply",
                       headers=headers).status_code == 409
    assert client.post(f"/api/ledgers/improvement/proposals/{pid}/approve",
                       headers=headers).json()["status"] == "approved"
    applied = client.post(f"/api/ledgers/improvement/proposals/{pid}/apply",
                          headers=headers).json()
    assert applied["status"] == "applied"
    new_threshold = applied["applied_value"]
    assert new_threshold > 0.60
    check = client.post("/api/ledgers/abstention/check", headers=headers,
                        json={"gate": "memory_write",
                              "importance": 0.58}).json()
    assert check["acted"] is False
    assert check["threshold"] == new_threshold

    # Rollback restores the exact prior threshold.
    rolled = client.post(
        f"/api/ledgers/improvement/proposals/{pid}/rollback",
        headers=headers).json()
    assert rolled["status"] == "rolled_back"
    assert rolled["restored_value"] == 0.55
    check = client.post("/api/ledgers/abstention/check", headers=headers,
                        json={"gate": "memory_write",
                              "importance": 0.58}).json()
    assert check["acted"] is True

    # Manual proposal with a failing pinned eval cannot apply.
    manual = client.post("/api/ledgers/improvement/proposals",
                         headers=headers, json={
                             "title": "raise too far",
                             "key": "memory_write_threshold", "to": 0.95,
                             "eval_cases": [{"confidence": 0.9,
                                             "outcome": "correct"}]}).json()
    assert manual["eval_result"]["passes"] is False
    client.post(
        f"/api/ledgers/improvement/proposals/{manual['id']}/approve",
        headers=headers)
    assert client.post(
        f"/api/ledgers/improvement/proposals/{manual['id']}/apply",
        headers=headers).status_code == 422
    assert client.post("/api/ledgers/improvement/proposals",
                       headers=headers, json={
                           "title": "bad key", "key": "prompt_text",
                           "to": 0.5}).status_code == 422

    # Verdict endpoint round-trips and validates.
    verdict = client.post("/api/ledgers/abstention/dec0/verdict",
                          headers=headers, json={"outcome": "correct"})
    assert verdict.json()["outcome"] == "correct"
    assert client.post("/api/ledgers/abstention/dec0/verdict",
                       headers=headers,
                       json={"outcome": "maybe"}).status_code == 422
    assert client.post("/api/ledgers/abstention/dec0/verdict",
                       headers=other,
                       json={"outcome": "correct"}).status_code == 404


def test_memory_extraction_gate_records_decision(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "ledger-memory")
    from backend.memory.extract import extract_from_turn
    from backend.models import User
    from sqlalchemy import select

    async def run():
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(
                User.username == "ledger-memory"))
        return await extract_from_turn(
            "Remember that my favourite colour is teal.",
            chat_id="chat-mem", user_id=user.id)

    saved = asyncio.run(run())
    decisions = client.get(
        "/api/ledgers/abstention/decisions?gate=memory_write",
        headers=headers).json()["decisions"]
    assert decisions, "gate decision was not recorded"
    assert decisions[0]["gate"] == "memory_write"
    # The sentence text is never stored in the decision record.
    assert "teal" not in json.dumps(decisions)
    assert "sentence_sha256" in decisions[0]["detail"]
    _ = saved  # storage itself is covered by memory tests; gate is ours
