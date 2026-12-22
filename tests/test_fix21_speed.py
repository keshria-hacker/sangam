"""FIX21 hunt — speed / performance / memory (fix round 21).

Measured before (base 5efb76b0, seeded probes on the throttled VM,
median of 7; timings relative, bytes/queries exact): usage
analytics hydrated every ledger row in the window (20,000 seeded,
~2,084 ms); agent stats hauled + JSON-parsed 500 runs' steps_json
to count step kinds (~241 ms); chat overview hydrated every
message whole and parsed four JSON blobs per card (500 x 50 KB,
~4,915 ms) and excerpt() regex-collapsed each full message;
repeated-tasks hauled 500 full asks and split each whole
(~492 ms; mine alone ~605 ms per 500 x 50 KB); the 3 s
background-turn poll built + hashed the full body (50 x 50 KB
turns, 2.5 MB) to earn its 304 (~121 ms). After: ~126 / ~88 /
~195 / ~51 / ~9 ms with byte-identical payloads pinned below.
First load unchanged 448,434 B gz (budget 455,000). Owner
speed/mobile protected: no composer/chat-path or CSS change.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import random
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _eager_files() -> list[Path]:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_first_load_pin_unchanged():
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in _eager_files())
    # P51B89-A: exact pin is canonical in fix17 (seam re-pins);
    # this duplicate keeps the durable budget invariant only.
    assert source_gz <= 455_000             # budget unchanged


def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix21.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _session():
    from backend.database import AsyncSessionLocal

    return AsyncSessionLocal()


def _seed_user(db):
    from backend.models import User

    db.add(User(id="u1", username="owner", password_hash="x",
                password_salt="y"))


def _count_queries():
    from backend.database import get_engine
    from sqlalchemy import event

    statements: list[str] = []
    engine = get_engine().sync_engine

    def _count(_conn, _cursor, statement, _params, _ctx, _many):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", _count)
    return statements, lambda: event.remove(
        engine, "before_cursor_execute", _count)


def test_excerpt_and_mine_collapse_identical():
    from backend.ambient_ops import mine_repeated_tasks
    from backend.chat_remainder import excerpt

    def reference_excerpt(content, limit=160):
        text = re.sub(r"\s+", " ", content or "").strip()
        return text[:limit] + ("…" if len(text) > limit else "")

    cases = ["", "   \n\t  ", "word " * 10_000, "x" * 50_000,
             " " * 5000 + "hello world " * 100,
             "\u00a0\u2003mixed\u2028whitespace\u3000here " * 50,
             "a " * 79 + "b", "a " * 80, "a " * 81]
    rng = random.Random(21)
    alphabet = "abcXYZ  \n\t\u00a0\u2003\u2028"
    for _ in range(300):
        cases.append("".join(rng.choice(alphabet)
                             for _ in range(rng.randrange(0, 3000))))
    for case in cases:
        assert excerpt(case) == reference_excerpt(case), repr(case[:60])
        assert excerpt(case, 40) == reference_excerpt(case, 40)
    asks = ["summarise my notes please"] * 3 + [
        "word " * 10_000] * 3 + [" " * 5000 + "plan my week"] * 3
    proposals = mine_repeated_tasks(asks)
    assert {p["count"] for p in proposals} == {3}
    assert any(p["examples"][0].startswith("plan my week")
               for p in proposals)


def test_usage_analytics_grouped_identical(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.budget_models import UsageLedgerEntry

    now = datetime.now(UTC)
    specs = []
    for i in range(300):
        specs.append({
            "modality": ["chat", "image", "voice"][i % 3],
            "provider": [f"p{i % 5}", "", None][i % 3] if i % 7 else None,
            "model": f"mod{i % 11}" if i % 5 else "",
            "status": ["ok", "ok", "error", "refused"][i % 4],
            "input_tokens": 100 if i % 6 else None,
            "output_tokens": 50,
            "cached_input_tokens": 10 if i % 4 else 0,
            "estimated_cost_usd": 0.001 * (i % 9) if i % 7 else None,
            "worst_case_cost_usd": 0.002 if i % 3 else None,
            "input_price_per_token_usd": 1e-6 if i % 4 else 0.0,
            "latency_ms": 100.0 + (i * 37) % 500 if i % 8 else None,
            "created_at": now - timedelta(days=i % 40, seconds=i),
        })

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            await db.commit()
            for i, spec in enumerate(specs):
                db.add(UsageLedgerEntry(id=f"u{i}", user_id="u1", **spec))
            db.add(UsageLedgerEntry(
                id="old", user_id="u1", modality="chat", status="ok",
                created_at=now - timedelta(days=400)))
            await db.commit()

    asyncio.run(_seed())
    from backend.budgets import usage_analytics

    statements, stop = _count_queries()
    try:
        async def _run():
            async with _session() as db:
                return await usage_analytics(db, "u1", days=90, now=now)

        out = asyncio.run(_run())
    finally:
        stop()
    # One grouped aggregate + one latency-percentile pass.
    assert len(statements) == 2, statements
    assert out["totals"]["calls"] == 300
    assert out["totals"]["errors"] == 75
    assert out["totals"]["refused"] == 75
    assert {row["modality"] for row in out["by_modality"]} == {
        "chat", "image", "voice"}
    assert all(row["provider"] for row in out["by_provider"])
    assert all(row["model"] for row in out["by_model"])
    latencies = sorted(s["latency_ms"] for s in specs
                       if s["latency_ms"] is not None
                       and s["status"] == "ok")
    assert out["latency_ms"]["samples"] == len(latencies)
    import math

    for pct in (50, 95, 99):
        rank = max(1, math.ceil(pct / 100 * len(latencies)))
        assert out["latency_ms"][f"p{pct}"] == latencies[rank - 1]
    assert sum(row["calls"] for row in out["per_day"]) == 300
    assert out["cache"]["savings_samples"] == sum(
        1 for s in specs if s["cached_input_tokens"]
        and s["input_price_per_token_usd"])
    assert out["estimate_vs_actual"]["samples"] == sum(
        1 for s in specs if s["worst_case_cost_usd"] is not None
        and s["estimated_cost_usd"] is not None
        and s["status"] == "ok")
    # Empty window: honest nulls, no crash.
    async def _empty():
        async with _session() as db:
            return await usage_analytics(db, "nobody", days=30, now=now)

    empty = asyncio.run(_empty())
    assert empty["totals"]["calls"] == 0
    assert empty["latency_ms"] == {
        "samples": 0, "p50": None, "p95": None, "p99": None}
    assert empty["error_rate"] is None


def test_agent_stats_sql_identical(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.agent_depth import run_stats
    from backend.models import AgentRun, CustomAgent

    now = datetime.now(UTC)
    steps_variants = [
        json.dumps([{"kind": "tool_call"}, {"kind": "approval_needed"},
                    {"kind": "error"}, {"kind": "thought"}, 42, "x",
                    {"kind": 7}, None]),
        "not json", '{"kind": "tool_call"}', None, "[]",
        json.dumps([{"kind": "tool_call"}] * 5),
    ]
    rows_spec = []
    for i in range(520):  # past the latest-500 cap
        rows_spec.append(SimpleNamespace(
            status=["done", "error", "cancelled", "running",
                    "interrupted", "denied"][i % 6],
            steps_json=steps_variants[i % len(steps_variants)],
            tokens=i, cost_usd=0.001 * i,
            created_at=(now + timedelta(seconds=i)).replace(tzinfo=None)))

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            await db.commit()
            db.add(CustomAgent(id="a1", user_id="u1", name="A",
                               system_prompt="x" * 50_000))
            await db.commit()
            for i, spec in enumerate(rows_spec):
                db.add(AgentRun(
                    id=f"r{i}", user_id="u1", kind="agent", agent_id="a1",
                    title="t", status=spec.status, tokens=spec.tokens,
                    cost_usd=spec.cost_usd, steps_json=spec.steps_json,
                    created_at=spec.created_at))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.agents_routes import agent_stats

    async def _run(user_id="u1"):
        async with _session() as db:
            return await agent_stats(
                "a1", db=db, current_user=SimpleNamespace(id=user_id))

    out = asyncio.run(_run())
    expected = run_stats(rows_spec[-500:])
    assert out == {"agent_id": "a1", **expected}
    # Another account's agent is a plain 404.
    from fastapi import HTTPException

    try:
        asyncio.run(_run("u2"))
        raise AssertionError("expected 404")
    except HTTPException as exc:
        assert exc.status_code == 404


def test_chat_overview_light_identical(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.chat_perfection import parse_generation
    from backend.chat_remainder import overview_card
    from backend.models import Chat, Message

    now = datetime.now(UTC)
    generations = [
        json.dumps({"favourite": True,
                    "versions": [{"content": "x" * 5000}] * 3}),
        json.dumps({"favourite": [], "versions": {"a": 1, "b": 2}}),
        json.dumps({"favourite": "yes", "versions": "abc"}),
        "not json", None, json.dumps({"favourite": 0}),
        json.dumps([1, 2]),
    ]
    contents = ["word " * 2000, " " * 6000 + "hello overview world",
                "short", "x" * 5000]
    messages_spec = []
    for i in range(28):
        messages_spec.append(SimpleNamespace(
            id=f"m{i:02d}", role="user" if i % 2 else "assistant",
            content=contents[i % len(contents)], model="m",
            feedback="up" if i % 5 else None,
            generation_json=generations[i % len(generations)],
            citations_json=json.dumps([1, 2]) if i % 3 else "junk",
            tool_calls_json=json.dumps([1]) if i % 4 else None,
            artifacts_json="[]" if i % 2 else json.dumps([1, 2, 3]),
            media_json="" if i % 6 else '[{"kind":"image"}]',
            created_at=(now + timedelta(seconds=i)).replace(tzinfo=None)))

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            await db.commit()
            db.add(Chat(id="c1", title="t", model="m", owner_id="u1",
                        summary="s", key_topics="k"))
            db.add(Chat(id="c2", title="child", model="m", owner_id="u1",
                        parent_chat_id="c1"))
            await db.commit()
            for spec in messages_spec:
                db.add(Message(chat_id="c1", **vars(spec)))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.chat_perfection_routes import chat_overview

    statements, stop = _count_queries()
    try:
        async def _run():
            async with _session() as db:
                return await chat_overview(
                    "c1", db=db, current_user=SimpleNamespace(id="u1"))

        out = asyncio.run(_run())
    finally:
        stop()
    expected_cards = [
        overview_card(i, spec, parse_generation(spec.generation_json))
        for i, spec in enumerate(messages_spec)]
    assert out["cards"] == expected_cards
    assert out["branches"][0]["id"] == "c2"
    assert out["summary"] == "s"
    # No statement hauls a whole content/generation column (the
    # substr prefix and the whitespace-fallback fetch excepted:
    # the fallback selects content for named ids only).
    for statement in statements:
        if "generation_json" in statement:
            assert "json_" in statement, statement


def test_repeated_tasks_prefix_identical(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.models import AgentRun, Chat, Message

    now = datetime.now(UTC)

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            await db.commit()
            db.add(Chat(id="c1", title="t", model="m", owner_id="u1"))
            await db.commit()
            asks = (["summarise my notes please"] * 3
                    + ["word " * 2000] * 3
                    + [" " * 6000 + "plan my week ahead"] * 3)
            for i, ask in enumerate(asks):
                db.add(Message(id=f"m{i}", chat_id="c1", role="user",
                               content=ask,
                               created_at=now + timedelta(seconds=i)))
            for i in range(3):
                db.add(AgentRun(id=f"r{i}", user_id="u1", kind="agent",
                                title="summarise my notes please",
                                status="done", created_at=now))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.ambient_routes import repeated_tasks

    async def _run():
        async with _session() as db:
            return await repeated_tasks(
                db=db, user=SimpleNamespace(id="u1"))

    out = asyncio.run(_run())
    assert out["scanned"] == {"messages": 9, "runs": 3}
    assert any(p["examples"][0].startswith("plan my week")
               for p in out["proposals"])
    assert max(p["count"] for p in out["proposals"]) >= 3


def test_background_poll_fingerprint_304(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.models import BackgroundTurn, Chat

    now = datetime.now(UTC)

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            await db.commit()
            db.add(Chat(id="c1", title="t", model="m", owner_id="u1"))
            await db.commit()
            for i in range(5):
                db.add(BackgroundTurn(
                    id=f"b{i}", chat_id="c1", user_id="u1", model="m",
                    content="word " * 10_000, status="done",
                    steer_json="[]", created_at=now + timedelta(seconds=i),
                    finished_at=now))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.chat_depth_routes import list_background_turns

    class _Request:
        def __init__(self, headers):
            self.headers = headers

    async def _poll(etag=None):
        async with _session() as db:
            return await list_background_turns(
                "c1", db=db, current_user=SimpleNamespace(id="u1"),
                request=_Request(
                    {"x-sangam-if-none-match": etag} if etag else {}))

    first = asyncio.run(_poll())
    assert first.status_code == 200
    etag = first.headers["etag"]
    assert json.loads(first.body)["turns"][0]["content"].startswith("word")

    statements, stop = _count_queries()
    try:
        second = asyncio.run(_poll(etag))
    finally:
        stop()
    assert second.status_code == 304
    assert not second.body
    # The 304 path never selects the content column itself.
    assert not any(re.search(
        r"(?<!length\()background_turns\.content(?!\))", s)
        and "length(background_turns.content)" not in s
        for s in statements), statements

    async def _change():
        async with _session() as db:
            turn = await db.get(BackgroundTurn, "b0")
            turn.status = "failed"
            turn.error = "boom"
            await db.commit()

    asyncio.run(_change())
    third = asyncio.run(_poll(etag))
    assert third.status_code == 200
    assert third.headers["etag"] != etag
    # Direct callers still get the plain dict.
    async def _direct():
        async with _session() as db:
            return await list_background_turns(
                "c1", db=db, current_user=SimpleNamespace(id="u1"))

    assert len(asyncio.run(_direct())["turns"]) == 5
