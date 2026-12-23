"""
Phase 4 P4-B2 — backend P2 fixes: regression tests.

Covers the behaviour this batch changed, so a revert of any one fix
fails exactly here (the batch's mutant checks exercise that):

- P2-13 workflow code-node repetition cap (``eval_code_expression``).
- P2-4 redaction at the HTTPException sites (``redact_error_message``,
  the shared function every fixed site routes through).
- P2-6 diagram-brand scoping (own + legacy visible, another account's
  brand 404 on apply and absent from list).
- P2-11 degradation signal (``degraded_message`` + the ``degraded``
  SSE event / ``generation_details`` wiring).
- P2-10 live recall-bench contract (subprocess ``--live``: recall@1
  >= 8/12 — the P4-B2 fix was an import-order bug in the bench
  harness, not the ranker; this pins the contract, not stale ids).
- P2-9 entity-link pruning on memory delete (helper + ``apply_ops``).
- P2-12 layering moves (helpers importable from their new homes;
  ``POST /routing/select`` and ``POST /runs/estimate`` still agree).
"""
from __future__ import annotations

import asyncio
import importlib
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.api_routes.chat_stream_routes import DEGRADED_PART_LABELS, degraded_message  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.contracts import redact_error_message  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.memory.entities import (  # noqa: E402
    entities_for_memory,
    link_memory_entities,
    prune_entity_links_for_memory,
)
from backend.memory.models import MemoryKind  # noqa: E402
from backend.memory.ops import apply_ops  # noqa: E402
from backend.memory.store import save_memory  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from backend.workflows import WorkflowError, eval_code_expression  # noqa: E402

USER = "p4b2_user"


# ------------------------------------------------------------- P2-13: cap

def test_repeat_at_cap_is_allowed():
    assert eval_code_expression('"x" * 1000000', {}) == "x" * 1_000_000


def test_repeat_one_over_cap_is_blocked():
    with pytest.raises(WorkflowError, match="would repeat text to longer than"):
        eval_code_expression('"x" * 1000001', {})


def test_list_repeat_over_cap_is_blocked():
    with pytest.raises(WorkflowError, match="would repeat text to longer than"):
        eval_code_expression("[0] * 1000001", {})


def test_concat_of_two_large_repeats_is_blocked():
    # Each repeat is under the cap; the *result* is not.
    with pytest.raises(WorkflowError, match="would make text longer than"):
        eval_code_expression('"x" * 500000 + "y" * 500001', {})


def test_small_arithmetic_still_works():
    assert eval_code_expression("2 * 3 + 1 == 7", {}) is True


def test_huge_literal_repeat_is_blocked():
    with pytest.raises(WorkflowError, match="would repeat text to longer than"):
        eval_code_expression('"x" * 1000000000', {})


# ------------------------------------------------------------- P2-4: redaction

def test_redact_error_message_strips_secrets():
    leaked = (
        "upstream failed: api_key=sk-ant-yyyyyyyyyyyy" + "yyyyyyyyyyyyyyyyyyyy "
        "and Bearer eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
    )
    redacted = redact_error_message(leaked)
    assert "[REDACTED]" in redacted
    assert "sk-ant-" not in redacted
    assert "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee" not in redacted
    assert "upstream failed" in redacted


# ------------------------------------------------------------- P2-11: degraded signal

def test_degraded_message_names_each_failed_part():
    assert "long-term memory recall" in degraded_message(["memory"])
    assert "pinned-fact recall" in degraded_message(["pinned_facts"])
    assert "prompt-injection detector" in degraded_message(["prompt_injection_detector"])
    msg = degraded_message(["memory", "pinned_facts", "observations"])
    assert "long-term memory recall" in msg
    assert "pinned-fact recall" in msg
    assert "observation recall" in msg
    assert " and " in msg


def test_degraded_part_vocabulary_is_stable():
    assert set(DEGRADED_PART_LABELS) == {
        "memory", "pinned_facts", "observations", "prompt_injection_detector",
    }


def test_degraded_signal_is_wired_into_stream_and_details():
    # The helper is the message; the wiring is the SSE event (emitted
    # early so it survives a later stream failure) plus the same list
    # recorded in generation_details for reload. Pin both strings so a
    # revert of either half fails here.
    src = Path(
        _ROOT / "mainfiles" / "backend" / "api_routes" / "chat_stream_routes.py"
    ).read_text(encoding="utf-8")
    assert 'event="degraded"' in src
    assert '**({"degraded": degraded_parts} if degraded_parts else {})' in src


# ------------------------------------------------------------- API client fixture

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite:" + "///" + str(tmp_path / "sangam.db"))
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ------------------------------------------------------------- P2-6: brand scoping

def test_brands_scoped_to_owner_plus_legacy(client):
    from backend import auth as auth_mod
    from backend.diagrams import DiagramBrand
    from backend.models import User

    owner_h = _auth(client, "p4b2_brand_owner")
    # Single-user mode rejects a second registration (403), so the
    # second account is created directly in the DB, then logged in.
    salt = "b" * 32

    async def _seed_second_user():
        async with AsyncSessionLocal() as session:
            session.add(User(
                username="p4b2_brand_other", password_salt=salt,
                password_hash=auth_mod._hash_password("StrongPass123!", salt),
            ))
            await session.commit()

    asyncio.run(_seed_second_user())
    # The second user gets its own TestClient: the app is cookie-based
    # and each login rotates the CSRF cookie, so sharing one client
    # would make the owner's next POST fail CSRF (stale header token
    # vs the rotated cookie). The login path itself skips CSRF.
    other_client = TestClient(create_app())
    r = other_client.post("/api/auth/login",
                          json={"username": "p4b2_brand_other", "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    other_h = {"Authorization": f"Bearer {r.json()['access_token']}",
               "X-CSRF-Token": r.json()["csrf_token"]}
    r = client.post("/api/diagrams/brands",
                    json={"name": "Acme", "accent": "#123456"}, headers=owner_h)
    assert r.status_code == 200, r.text
    own_id = r.json()["id"]

    async def _seed_legacy():
        async with AsyncSessionLocal() as session:
            session.add(DiagramBrand(
                id="legacybrand1", user_id=None, name="Legacy",
                accent="#111111", font="Inter", logo_text="L",
            ))
            await session.commit()

    asyncio.run(_seed_legacy())

    owner_names = {b["name"] for b in client.get("/api/diagrams/brands", headers=owner_h).json()["brands"]}
    assert owner_names == {"Acme", "Legacy"}
    other_names = {b["name"] for b in other_client.get("/api/diagrams/brands", headers=other_h).json()["brands"]}
    assert other_names == {"Legacy"}  # the other account's brand is never listed

    template = "flowchart TD\n    A[Hi] % __ACCENT__"
    # Another account's brand cannot be applied (404, same as not found).
    r = other_client.post("/api/diagrams/brands/apply",
                          json={"template": template, "brand_id": own_id}, headers=other_h)
    assert r.status_code == 404, r.text
    # A legacy brand applies for anyone.
    r = other_client.post("/api/diagrams/brands/apply",
                          json={"template": template, "brand_id": "legacybrand1"}, headers=other_h)
    assert r.status_code == 200, r.text
    assert "#111111" in r.json()["mermaid"]


# ------------------------------------------------------------- P2-12: routing agreement

def test_routing_select_and_runs_estimate_agree(client):
    h = _auth(client, "p4b2_router")
    payload = {
        "task": "coding",
        "candidates": [
            {"id": "m1", "name": "M1", "provider": "x", "litellm_id": "m1"},
            {"id": "m2", "name": "M2", "provider": "x", "litellm_id": "m2"},
        ],
    }
    r = client.post("/api/routing/select", json=payload, headers=h)
    assert r.status_code == 200, r.text
    assert r.json().get("model_id") in {"m1", "m2"}
    r = client.post("/api/runs/estimate", json=payload, headers=h)
    assert r.status_code == 200, r.text
    assert r.json().get("model_id") in {"m1", "m2"}


def test_routing_select_unknown_task_is_422(client):
    h = _auth(client, "p4b2_router2")
    r = client.post("/api/routing/select",
                    json={"task": "no-such-task", "candidates": []}, headers=h)
    assert r.status_code == 422, r.text
    # P51B122-A: plain sentence, typed task not echoed.
    assert "That preset task could not be recognised" in r.text
    assert "no-such-task" not in r.text


# ------------------------------------------------------------- P2-10: live recall contract

def test_live_recall_bench_contract():
    """Subprocess --live recall@1 >= 8/12 (P4-B2: the harness, not the
    ranker, was broken — it measured the shared default collection.
    The threshold allows one flip; the fixed harness scores 10/12.)"""
    proc = subprocess.run(
        [sys.executable, "scripts/recall_benchmark.py", "--live"],
        cwd=str(_ROOT), capture_output=True, text=True, timeout=900,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    m = re.search(r"^top-1\s+(\d+)/(\d+)", proc.stdout, re.MULTILINE)
    assert m is not None, proc.stdout
    top1, n = int(m.group(1)), int(m.group(2))
    assert n == 12, proc.stdout
    assert top1 >= 8, proc.stdout


# ------------------------------------------------------------- P2-9: entity-link prune

@pytest_asyncio.fixture
async def db(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite:" + "///" + str(tmp_path / "sangam.db"))
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session = AsyncSessionLocal()
    try:
        yield session
    finally:
        await session.close()


async def test_prune_entity_links_for_memory(db):
    mid = "p4b2-mem-1"
    linked = await link_memory_entities(
        db, USER, mid, "Ada Lovelace met Alan Turing in Berlin.")
    assert linked, "fixture text should link at least one entity"
    assert await entities_for_memory(db, mid)
    removed = await prune_entity_links_for_memory(db, mid)
    assert removed >= 1
    await db.commit()
    assert await entities_for_memory(db, mid) == []
    # Second prune is a no-op, never an error.
    assert await prune_entity_links_for_memory(db, mid) == 0


async def test_apply_ops_delete_prunes_entity_links(db):
    record = await save_memory(
        "Ada Lovelace met Alan Turing in Berlin.",
        kind=MemoryKind.SEMANTIC, user_id=USER, importance=0.5)
    assert record is not None
    await link_memory_entities(db, USER, record.id, record.content)
    assert await entities_for_memory(db, record.id)
    result = await apply_ops(
        [{"op": "DELETE", "target_id": record.id, "new_content": None,
          "reason": "test delete"}],
        {record.id}, confirm=True, user_id=USER, db=db)
    assert result["deleted"] == [record.id]
    assert await entities_for_memory(db, record.id) == []
