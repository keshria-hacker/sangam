"""P38-AUTO-AGENT: fit/distribution/code-graph/image-prompt/knowledge
single-call siblings exactly-once (the P37 leftover).

Benchmark/batch-inference/subscription-ask, eval-loop run + public
embed chat, code-graph tour notes + domain labels, image-prompt/
describe/caption and knowledge grounded-answer/LLM-grade/extract-save
spent model calls (or saved duplicate rows) with no client
idempotency key and no global budget reservation. A replay returns
the ORIGINAL stored result (secret-scrubbed), never a second spend;
budget/corrupt-cap and pre-effect refusals burn no intent.
Explain-change is deterministic (no spend): bounded, never claimed.
Email still has NO agent send tool; nothing auto-activates.
"""
from __future__ import annotations

import asyncio
import base64
import os
import struct
import sys
import threading
import zlib
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_LEAK = "access_key=leak-38"


def _run(coro):
    return asyncio.run(coro)


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.distribution  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p38user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p38user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return _run(_probe())


def _fake_stream(monkeypatch, calls, delay=0.0):
    from backend import llm

    async def _stream(model_id, messages, db, **kwargs):
        calls.append(model_id)
        if delay:
            await asyncio.sleep(delay)
        text = "\n".join(str(m.get("content") or "") for m in messages)
        if "plain-English sentence for each" in text:
            lines = [ln for ln in text.splitlines()
                     if ln[:2].rstrip(".").isdigit()]
            yield "\n".join(
                f"{i + 1}. Does a thing {_LEAK}"
                for i in range(max(1, len(lines))))
        elif "domain label" in text:
            lines = [ln for ln in text.splitlines()
                     if ln[:2].rstrip(".").isdigit()]
            yield "\n".join(
                f"{i + 1}. Core {_LEAK}"
                for i in range(max(1, len(lines))))
        elif "ONLY from the numbered sources" in text:
            yield f"Paris is the capital [1] {_LEAK}"
        elif "Describe" in text or "describe" in text:
            yield f"A tiny picture {_LEAK}"
        else:
            yield f"hello {_LEAK}"

    monkeypatch.setattr(llm, "stream_completion", _stream)
    return llm


def _cap(user_id, value):
    """value: None deletes, int sets cap, str corrupts the cap row."""
    from backend.run_guardrails import RunBudget

    async def _apply():
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete, text

        async with AsyncSessionLocal() as db:
            if value is None:
                await db.execute(delete(RunBudget).where(
                    RunBudget.id == "bud-p38"))
            elif await db.get(RunBudget, "bud-p38") is None:
                db.add(RunBudget(id="bud-p38", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
                if isinstance(value, str):
                    await db.flush()
                    await db.execute(text(
                        "UPDATE run_budgets SET token_cap=:v "
                        "WHERE id='bud-p38'"), {"v": value})
            else:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v "
                    "WHERE id='bud-p38'"), {"v": value})
            await db.commit()

    _run(_apply())


def _tiny_png_b64():
    def chunk(kind, data):
        raw = kind + data
        return (struct.pack(">I", len(data)) + raw
                + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00\x00\xff\x00"
                         b"\x00\x00\x00\xff\xff\xff\xff")
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", idat) + chunk(b"IEND", b""))
    return base64.b64encode(png).decode()


# ---------------------------------------------------------------- fit

def test_fit_benchmark_and_batch_run_once_scrubbed(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p38fit.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    # Remote refusal is pre-effect: burns no intent.
    body = {"model_id": "mock::a", "prompt": f"hi {_LEAK}",
            "idempotency_key": "bench-1"}
    refused = client.post("/api/models/benchmark", headers=headers,
                          json=body)
    assert refused.status_code == 422, refused.text
    assert calls == []
    body["allow_remote"] = True
    first = client.post("/api/models/benchmark", headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-38" not in first.text
    again = client.post("/api/models/benchmark", headers=headers, json=body)
    assert again.json()["deduplicated"] is True
    assert "not run again" in again.text
    assert len(calls) == 1
    listed = client.get("/api/models/benchmarks", headers=headers)
    assert len(listed.json()["benchmarks"]) == 1  # no duplicate row
    assert "leak-38" not in listed.text  # stored prompt scrubbed
    # Reserved key prefix + unbounded inputs refused at the door.
    bad = client.post("/api/models/benchmark", headers=headers, json={
        "model_id": "mock::a", "allow_remote": True,
        "idempotency_key": "sched:x"})
    assert bad.status_code == 422, bad.text
    bad = client.post("/api/models/benchmark", headers=headers, json={
        "model_id": "m" * 301, "allow_remote": True})
    assert bad.status_code == 422, bad.text

    batch = {"model_id": "mock::a", "allow_remote": True,
             "prompts": ["one", "two"], "idempotency_key": "batch-1"}
    first = client.post("/api/models/batch-inference",
                        headers=headers, json=batch)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-38" not in first.text
    before = len(calls)
    again = client.post("/api/models/batch-inference",
                        headers=headers, json=batch)
    assert again.json()["deduplicated"] is True
    assert again.json()["results"] == first.json()["results"]
    assert len(calls) == before  # no second spend


def test_fit_concurrent_same_key_and_budget_burn_no_intent(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p38fitconc.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _fake_stream(monkeypatch, calls, delay=0.05)
    # P42 seam: mock:: is local/free and never cap-refused now;
    # a paid model keeps the cap/corrupt-cap refusal pinned.
    body = {"model_id": "paid-model", "allow_remote": True,
            "idempotency_key": "race-1"}
    _cap(user_id, 1)
    refused = client.post("/api/models/benchmark", headers=headers,
                          json=body)
    assert refused.status_code == 429, refused.text
    _cap(user_id, "many")  # corrupt cap fails closed
    corrupt = client.post("/api/models/benchmark", headers=headers,
                          json=body)
    assert corrupt.status_code == 429, corrupt.text
    assert calls == []
    _cap(user_id, None)
    results = []

    def _post_thread():
        results.append(client.post("/api/models/benchmark",
                                   headers=headers, json=body))

    threads = [threading.Thread(target=_post_thread) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    for r in results:
        assert r.status_code in (200, 409), r.text


def test_subscription_ask_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p38sub.db")
    headers, _ = _auth(client)
    calls = []
    from backend import subscription_clis

    def _ask(cli_id, prompt, root, timeout_s):
        calls.append(cli_id)
        return {"cli": cli_id, "reply": f"done {_LEAK}"}

    monkeypatch.setattr(subscription_clis, "ask_subscription_cli", _ask)
    body = {"prompt": "hi", "idempotency_key": "sub-1"}
    refused = client.post("/api/system/subscription-clis/claude/ask",
                          headers=headers, json=body)
    assert refused.status_code == 422, refused.text  # confirm required
    assert calls == []  # pre-effect: intent not burned
    body["confirm"] = True
    first = client.post("/api/system/subscription-clis/claude/ask",
                        headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-38" not in first.text
    again = client.post("/api/system/subscription-clis/claude/ask",
                        headers=headers, json=body)
    assert again.json()["deduplicated"] is True
    assert len(calls) == 1


# --------------------------------------------------------- distribution

def test_eval_loop_run_once_reply_scrubbed(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p38eval.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _fake_stream(monkeypatch, calls)

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.distribution import EvalCase, EvalDataset

        async with AsyncSessionLocal() as db:
            ds = EvalDataset(id="ds-p38", user_id=user_id, name="D",
                             approved=True)
            db.add(ds)
            db.add(EvalCase(id="case-p38", dataset_id="ds-p38",
                            user_id=user_id, prompt="Say hello",
                            reference_reply="hello", rating=1,
                            source_kind="chat_message", source_id="m1"))
            await db.commit()

    _run(_seed())
    body = {"models": ["paid-model"], "idempotency_key": "eval-1"}  # P42: paid, cap-refusable
    _cap(user_id, "many")
    refused = client.post(
        "/api/distribution/eval-loop/datasets/ds-p38/run",
        headers=headers, json=body)
    assert refused.status_code == 429, refused.text
    assert calls == []
    _cap(user_id, None)
    first = client.post("/api/distribution/eval-loop/datasets/ds-p38/run",
                        headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-38" not in first.text
    again = client.post("/api/distribution/eval-loop/datasets/ds-p38/run",
                        headers=headers, json=body)
    assert again.json()["deduplicated"] is True
    assert len(calls) == 1
    results = client.get(
        "/api/distribution/eval-loop/datasets/ds-p38/results",
        headers=headers)
    assert len(results.json()["results"]) == 1  # no duplicate row
    assert "leak-38" not in results.text  # stored reply scrubbed


def test_embed_chat_once_cap_counts_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p38embed.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _fake_stream(monkeypatch, calls)
    pat = client.post("/api/security/api-tokens", headers=headers,
                      json={"name": "embed", "scopes": ["chat"]})
    assert pat.status_code in (200, 201), pat.text
    resp = client.post("/api/distribution/embeds", headers=headers, json={
        "name": "Site chat", "pat_id": pat.json()["id"],
        "origins": ["https://example.com"], "model_id": "paid-model",  # P42: paid, cap-refusable
        "daily_message_limit": 2, "daily_usd_cap": 0})
    assert resp.status_code == 201, resp.text
    widget_id = resp.json()["widget"]["id"]
    key = resp.json()["embed_key"]
    url = f"/api/public/embed/{widget_id}/chat"
    origin = {"Origin": "https://example.com"}
    body = {"key": key, "message": "hi", "idempotency_key": "emb-1"}
    _cap(user_id, "many")  # corrupt global cap fails closed, no cap burn
    refused = client.post(url, json=body, headers=origin)
    assert refused.status_code == 429, refused.text
    assert calls == []
    _cap(user_id, None)
    first = client.post(url, json=body, headers=origin)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-38" not in first.text
    again = client.post(url, json=body, headers=origin)
    assert again.status_code == 200, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["reply"] == first.json()["reply"]
    assert len(calls) == 1
    listed = client.get("/api/distribution/embeds", headers=headers)
    assert listed.json()["widgets"][0]["today"]["messages"] == 1


# ------------------------------------------------------------ code-graph

def test_code_graph_tour_and_domains_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p38graph.db")
    headers, _ = _auth(client)
    ws = tmp_path / "ws"
    (ws / "pkg").mkdir(exist_ok=True)
    (ws / "pkg" / "core.py").write_text(
        "def alpha():\n    return beta()\n\ndef beta():\n    return 1\n", encoding="utf-8")
    (ws / "pkg" / "util.py").write_text(
        "from pkg.core import alpha\n\ndef gamma():\n    return alpha()\n", encoding="utf-8")
    calls = []
    _fake_stream(monkeypatch, calls)
    body = {"save": True, "with_notes": True, "model_id": "mock::a",
            "idempotency_key": "tour-1"}
    first = client.post("/api/code-graph/tour", headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-38" not in first.text
    before = len(calls)
    again = client.post("/api/code-graph/tour", headers=headers, json=body)
    assert again.json()["deduplicated"] is True
    assert again.json()["document_id"] == first.json()["document_id"]
    assert len(calls) == before

    async def _docs():
        from backend.database import AsyncSessionLocal
        from backend.models import UploadedFile
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(UploadedFile).where(
                UploadedFile.filename.like("Guided tour%")))).scalars().all()
            return [(r.filename, r.extracted_text or "") for r in rows]

    docs = _run(_docs())
    assert len(docs) == 1  # no duplicate tour document
    assert "leak-38" not in docs[0][1]  # notes scrubbed before storage

    dom = client.get("/api/code-graph/domains", headers=headers, params={
        "with_labels": "true", "model_id": "mock::a",
        "idempotency_key": "dom-1"})
    assert dom.status_code == 200, dom.text
    assert "leak-38" not in dom.text
    before = len(calls)
    dom2 = client.get("/api/code-graph/domains", headers=headers, params={
        "with_labels": "true", "model_id": "mock::a",
        "idempotency_key": "dom-1"})
    assert dom2.json()["deduplicated"] is True
    assert len(calls) == before

    # Explain-change is deterministic: bounded, never claimed/spent.
    ok = client.post("/api/code-graph/explain-change", headers=headers,
                     json={"diff": "--- a/pkg/core.py\n+++ b/pkg/core.py\n"})
    assert ok.status_code == 200, ok.text
    huge = client.post("/api/code-graph/explain-change", headers=headers,
                       json={"diff": "x" * 200_001})
    assert huge.status_code == 422, huge.text


# ----------------------------------------------------------------- image

def test_image_prompt_describe_caption_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p38img.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    from backend import llm

    async def _default(db, user_id=None):
        return "mock::a"

    monkeypatch.setattr(llm, "default_model_id", _default)
    from backend import image_ops
    from backend.image_gen.engines import GeneratedImage

    edit_calls = []

    class _Engine:
        name = "fake"

        def edits(self, image_bytes, prompt, _mask):
            edit_calls.append(prompt)
            return [GeneratedImage(data=image_bytes,
                                   mime_type="image/png")]

    monkeypatch.setattr(image_ops, "get_engine", _Engine)
    png = _tiny_png_b64()
    body = {"image_b64": png, "prompt": f"make it blue {_LEAK}",
            "idempotency_key": "img-1"}
    first = client.post("/api/image/image-prompt", headers=headers,
                        json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-38" not in first.text  # recipe prompt scrubbed
    again = client.post("/api/image/image-prompt", headers=headers,
                        json=body)
    assert again.json()["deduplicated"] is True
    assert again.json()["images"][0]["id"] == \
        first.json()["images"][0]["id"]  # no duplicate attachment
    assert len(edit_calls) == 1  # engine spent once
    assert "leak-38" not in edit_calls[0]

    desc = {"image_b64": png, "prompt": "Describe this",
            "idempotency_key": "desc-1"}
    first = client.post("/api/image/describe", headers=headers, json=desc)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-38" not in first.text
    before = len(calls)
    again = client.post("/api/image/describe", headers=headers, json=desc)
    assert again.json()["deduplicated"] is True
    assert len(calls) == before

    from backend import pixel_rag
    vision_calls = []

    async def _vision(messages):
        vision_calls.append(1)
        return f"A chart {_LEAK}"

    async def _reader(db, user_id=None):
        return "mock-vision", _vision

    monkeypatch.setattr(pixel_rag, "vision_reader", _reader)
    cap = {"image_b64": png, "alt": "chart", "idempotency_key": "cap-1"}
    first = client.post("/api/image/caption", headers=headers, json=cap)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-38" not in first.text
    again = client.post("/api/image/caption", headers=headers, json=cap)
    assert again.json()["deduplicated"] is True
    assert len(vision_calls) == 1


# ------------------------------------------------------------- knowledge

def test_knowledge_grounded_once_and_abstain_burns_no_intent(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p38know.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    from backend.api_routes import knowledge_routes as kr

    state = {"weak": True}

    async def _retrieve(**kwargs):
        if state["weak"]:
            return {"results": [], "grade": "weak"}
        return {"grade": "strong", "results": [{
            "file_id": "f1", "filename": "geo.md",
            "citation": {"file_id": "f1", "filename": "geo.md",
                         "chunk_index": 0, "quote": "Paris is capital",
                         "char_start": 0, "char_end": 16,
                         "section_title": ""}}]}

    monkeypatch.setattr(kr, "retrieve_knowledge", _retrieve)
    body = {"question": "capital?", "model": "mock::a",
            "idempotency_key": "gnd-1"}
    abstained = client.post("/api/knowledge/grounded-answer",
                            headers=headers, json=body)
    assert abstained.status_code == 200, abstained.text
    assert abstained.json()["abstained"] is True
    assert calls == []  # pre-spend refusal burns no intent
    state["weak"] = False
    first = client.post("/api/knowledge/grounded-answer",
                        headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-38" not in first.text
    again = client.post("/api/knowledge/grounded-answer",
                        headers=headers, json=body)
    assert again.json()["deduplicated"] is True
    assert len(calls) == 1


def test_knowledge_llm_grade_once_and_budget_degrades(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p38grade.db")
    _auth(client)
    user_id = _user_id()
    from backend.api_routes.knowledge_routes import llm_grade_evidence
    from backend.memory import extract_llm

    calls = []

    async def _complete(db, messages, user_id=None, max_tokens=50):
        calls.append(1)
        return "0.9"

    monkeypatch.setattr(extract_llm, "complete_text", _complete)
    from backend import llm

    async def _default(db, user_id=None):
        return "paid-model"  # P42: paid, cap-refusable

    monkeypatch.setattr(llm, "default_model_id", _default)
    results = [{"text": "Paris is capital", "citation": {}}]

    async def _grade(key):
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            return await llm_grade_evidence(
                db, "capital?", results, user_id=user_id,
                idempotency_key=key)

    _cap(user_id, "many")
    assert _run(_grade("grade-1")) is None  # corrupt cap: no spend
    assert calls == []
    _cap(user_id, None)
    assert _run(_grade("grade-1")) == 0.9
    assert _run(_grade("grade-1")) == 0.9  # replay, no second spend
    assert len(calls) == 1


def test_knowledge_extract_save_once_concurrent(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p38extract.db")
    headers, _ = _auth(client)
    from backend import web_extract

    async def _extract(url):
        await asyncio.sleep(0.05)
        return {"url": url, "title": "Page", "markdown": "# Hi\nbody",
                "truncated": False}

    monkeypatch.setattr(web_extract, "extract_url", _extract)
    body = {"url": "https://example.com/page", "save": True,
            "idempotency_key": "ext-1"}
    results = []

    def _post_thread():
        results.append(client.post("/api/knowledge/extract",
                                   headers=headers, json=body))

    threads = [threading.Thread(target=_post_thread) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for r in results:
        assert r.status_code in (200, 409), r.text
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]

    async def _files():
        from backend.database import AsyncSessionLocal
        from backend.models import UploadedFile
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            return await db.scalar(select(func.count()).select_from(
                UploadedFile))

    assert _run(_files()) == 1


def test_frontend_sends_intent_keys():
    fit = (_ROOT / "mainfiles/frontend/js/features/create"
           / "fit.js").read_text(encoding="utf-8")
    dist = (_ROOT / "mainfiles/frontend/js/features/settings"
            / "distribution.js").read_text(encoding="utf-8")
    know = (_ROOT / "mainfiles/frontend/js/features/knowledge"
            / "knowledge.js").read_text(encoding="utf-8")
    image = (_ROOT / "mainfiles/frontend/js/features/image"
             / "image.js").read_text(encoding="utf-8")
    for text in (fit, dist, know, image):
        assert "idempotency_key" in text
        assert "intent" in text.lower()


def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
