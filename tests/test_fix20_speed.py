"""FIX20 hunt — speed / performance / memory (fix round 20).

Measured before (base 1ef1161f, seeded probes on the throttled VM,
median): engineering list asked one stages query per pipeline
(100 pipelines = 101 queries, ~112 ms); published-pages list
hauled every full snapshot to read 20,000 chars for text
direction (200 x 50 KB, ~2.8 s) and revoke-all loaded every live
page/widget whole unbounded; skill-graph/freshness hauled every
agent's system prompt for id/name/skill_names; calibration loaded
every decision whole + parsed three JSON blobs (5,000 seeded,
~1.3 s); life summary hauled every note (5,000 seeded, ~1.1 s)
for capped shown lists; startup reconciles (backup/durable/agent
runs) did one UPDATE per stale row (200 stale = 201 queries each);
the exact-match response cache was count-bounded (256) but not
byte-bounded (256 x 50 KB replies = 12.8 MB of text alone) and
its per-owner stats map was unbounded. First load unchanged
447,293 B gz (budget 455,000). Owner speed/mobile protected: no
composer/chat-path or CSS change.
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

from tests.route_request import empty_request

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
        f"sqlite+aiosqlite:///{tmp_path / 'fix20.db'}")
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
    """(statements, stop) — count SQL statements until stop()."""
    from backend.database import get_engine
    from sqlalchemy import event

    statements: list[str] = []
    engine = get_engine().sync_engine

    def _count(_conn, _cursor, statement, _params, _ctx, _many):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", _count)
    return statements, lambda: event.remove(
        engine, "before_cursor_execute", _count)


def test_engineering_list_one_stages_query(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.auth import tool_owner_id
    from backend.engineering_models import (
        EngineeringPipeline,
        EngineeringStage,
    )

    now = datetime.now(UTC).replace(tzinfo=None)

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            for i in range(20):
                db.add(EngineeringPipeline(
                    id=f"p{i}", user_id="u1", title=f"t{i}", goal="g",
                    current_stage="plan",
                    created_at=now - timedelta(minutes=i)))
                for j in (2, 0, 1):  # inserted out of position order
                    db.add(EngineeringStage(
                        id=f"s{i}-{j}", pipeline_id=f"p{i}",
                        stage=f"st{j}", artifact=f"a{j}", position=j))
            db.add(EngineeringPipeline(
                id="other", user_id="u2", title="x", goal="g",
                current_stage="", created_at=now))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.engineering_routes import list_pipelines

    token = tool_owner_id.set("u1")
    statements, stop = _count_queries()
    try:
        async def _run():
            async with _session() as db:
                return await list_pipelines(db)

        out = asyncio.run(_run())
    finally:
        stop()
        tool_owner_id.reset(token)
    # 20 pipelines: pipelines + one batched stages query (was 21).
    assert len(statements) == 2, statements
    assert [p["id"] for p in out] == [f"p{i}" for i in range(20)]
    assert [s["stage"] for s in out[0]["stages"]] == ["st0", "st1", "st2"]
    assert out[0]["stages"][1]["artifact"] == "a1"


def test_pages_list_light_and_revoke_all_bulk(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.distribution_models import EmbedWidget, PublishedPage

    big = "x" * 50_000
    rtl = "اردو " * 10_000  # RTL letters dominate the first 20k

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            db.add(PublishedPage(
                id="pg1", user_id="u1", kind="note", source_id="n1",
                title="Latin", content=big, token_hash="a" * 64))
            db.add(PublishedPage(
                id="pg2", user_id="u1", kind="note", source_id="n2",
                title="Urdu", content=rtl, token_hash="b" * 64))
            db.add(PublishedPage(
                id="pg3", user_id="u1", kind="note", source_id="n3",
                title="Gone", content=big, token_hash="c" * 64,
                revoked_at=datetime.now(UTC)))
            db.add(EmbedWidget(
                id="w1", user_id="u1", name="W", pat_id="pat1",
                key_hash="d" * 64))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.distribution_routes import (
        RevokeAllIn,
        list_pages,
        revoke_all_distribution,
    )

    async def _run():
        async with _session() as db:
            pages = await list_pages(db=db, user=SimpleNamespace(id="u1"))
            counts = await revoke_all_distribution(
                RevokeAllIn(), db=db, user=SimpleNamespace(id="u1"))
            again = await revoke_all_distribution(
                RevokeAllIn(), db=db, user=SimpleNamespace(id="u1"))
            return pages, counts, again

    pages, counts, again = asyncio.run(_run())
    by_id = {p["id"]: p for p in pages["pages"]}
    assert by_id["pg1"]["dir"] == "ltr"
    assert by_id["pg2"]["dir"] == "rtl"
    assert "content" not in by_id["pg1"]
    # Only live rows counted; second revoke-all is a no-op.
    assert counts == {"ok": True, "pages_revoked": 2, "embeds_revoked": 1}
    assert again == {"ok": True, "pages_revoked": 0, "embeds_revoked": 0}


def test_skill_graph_and_freshness_light_columns(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.models import CustomAgent, ModelSkillBinding

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            await db.commit()
            db.add(CustomAgent(
                id="a1", user_id="u1", name="Agent One",
                system_prompt="x" * 50_000,
                skill_names='["s1", "s2"]'))
            db.add(ModelSkillBinding(
                user_id="u1", model_id="m1", skill_names='["s2", "s3"]'))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.agents_routes import (
        agent_skill_graph,
        registry_freshness,
    )

    statements, stop = _count_queries()
    try:
        async def _run():
            async with _session() as db:
                user = SimpleNamespace(id="u1")
                graph = await agent_skill_graph(db=db, current_user=user)
                fresh = await registry_freshness(db=db, current_user=user)
                return graph, fresh

        graph, fresh = asyncio.run(_run())
    finally:
        stop()
    # No statement hauls the system prompt column.
    assert not any("system_prompt" in s for s in statements), statements
    agent_nodes = [n for n in graph["nodes"] if n.get("kind") == "agent"]
    assert [n["label"] for n in agent_nodes] == ["Agent One"]
    assert set(fresh["bound_missing_skills"]) == {"s1", "s2", "s3"}


def test_calibration_grouped_counts_identical(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.typed_decision_models import DecisionRecord

    rows_spec = []
    for i in range(60):
        rows_spec.append({
            "engine": "local" if i % 2 else "provider",
            "outcome": ["acted", "pending", "routed-to-human"][i % 3],
            "abstained": i % 7 == 0,
            "user_verdict": ("correct" if i % 5 == 0 else
                             "incorrect" if i % 5 == 1 else None),
        })

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            for i, spec in enumerate(rows_spec):
                db.add(DecisionRecord(
                    id=f"d{i}", user_id="u1", question="q" * 2000,
                    question_type="choice",
                    probabilities_json=json.dumps({"pad": "x" * 2000}),
                    evidence_json=json.dumps({"pad": "y" * 2000}),
                    unknown_probability=0.1, confidence=0.9,
                    threshold_applied=0.5, **spec))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.typed_decisions_routes import get_calibration
    from backend.typed_decisions import calibration_summary

    async def _run():
        async with _session() as db:
            return await get_calibration(
                db=db, user=SimpleNamespace(id="u1"))

    assert asyncio.run(_run()) == calibration_summary(rows_spec)
    # Weighted rows equal expanded rows in the shared summary.
    weighted = [{**rows_spec[0], "_count": 3}]
    assert calibration_summary(weighted) == calibration_summary(
        [rows_spec[0]] * 3)


def test_life_summary_light_notes_patched(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.life_data import summarise
    from backend.life_models import LifeEntry

    now = datetime.now(UTC).replace(tzinfo=None)

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            for i in range(30):
                db.add(LifeEntry(
                    id=f"l{i:02d}", user_id="u1",
                    kind=["expense", "income", "reminder", "shopping"][i % 4],
                    title=f"e{i}", note="n" * 2000, category="food",
                    amount=10.5, currency="INR",
                    due_at=now - timedelta(days=1) if i % 4 == 2 else None,
                    done=False, created_at=now, updated_at=now))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.life_routes import life_summary

    async def _run():
        async with _session() as db:
            summary = await life_summary(
                request=empty_request(),
                db=db, user=SimpleNamespace(id="u1"))
            from sqlalchemy import select

            rows = (await db.execute(select(LifeEntry).where(
                LifeEntry.user_id == "u1"))).scalars().all()
            return summary, summarise(list(rows))

    summary, expected = asyncio.run(_run())
    assert summary == expected
    assert summary["overdue_reminders"][0]["note"] == "n" * 2000


def test_reconciles_one_update_each(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.backup_models import BackupRun
    from backend.durable_task_models import DurableTask
    from backend.models import AgentRun

    now = datetime.now(UTC)
    naive = now.replace(tzinfo=None)

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            await db.commit()
            for i in range(30):
                db.add(BackupRun(
                    id=f"b{i}", user_id="u1", status="running",
                    created_at=naive - timedelta(hours=10)))
                db.add(DurableTask(
                    id=f"t{i}", user_id="u1", status="claimed",
                    payload_json=json.dumps({"pad": "x" * 2000}),
                    claimed_at=now - timedelta(hours=2), claimed_by="w"))
                db.add(AgentRun(
                    id=f"r{i}", user_id="u1", kind="agent", title="t",
                    status="running"))
            # Fresh rows must survive every reconcile.
            db.add(BackupRun(id="bfresh", user_id="u1", status="running",
                             created_at=naive))
            db.add(DurableTask(
                id="tfresh", user_id="u1", status="claimed",
                claimed_at=now, claimed_by="w"))
            db.add(AgentRun(id="rdone", user_id="u1", kind="agent",
                            title="t", status="done"))
            await db.commit()

    asyncio.run(_seed())
    from backend.backup_jobs import reconcile_stale_backup_runs
    from backend.durable_tasks import reconcile_stale_tasks
    from backend.run_history import reconcile_interrupted_agent_runs

    statements, stop = _count_queries()
    try:
        async def _run():
            async with _session() as db:
                backups = await reconcile_stale_backup_runs(db)
            durable = await reconcile_stale_tasks()
            runs = await reconcile_interrupted_agent_runs()
            return backups, durable, runs

        counts = asyncio.run(_run())
    finally:
        stop()
    assert counts == (30, 30, 30)
    updates = [s for s in statements
               if s.lstrip().upper().startswith("UPDATE")]
    assert len(updates) == 3, updates

    async def _check():
        async with _session() as db:
            fresh = await db.get(BackupRun, "bfresh")
            task = await db.get(DurableTask, "tfresh")
            done = await db.get(AgentRun, "rdone")
            stale = await db.get(BackupRun, "b0")
            return fresh.status, task.status, done.status, stale.status

    assert asyncio.run(_check()) == (
        "running", "claimed", "done", "failed")


def test_response_cache_byte_bounded_and_stats_lru():
    from backend.context_efficiency import CACHE_MAX_BYTES, ResponseCache

    cache = ResponseCache()
    big = "x" * 100_000
    for i in range(256):
        cache.put("u1", f"k{i}", "m", {"text": big}, 3600)
    assert cache._entries_bytes <= CACHE_MAX_BYTES
    # Newest entry still hits; oldest were evicted for bytes.
    assert cache.get("u1", "k255")["payload"]["text"] == big
    assert cache.get("u1", "k0") is None
    # A single reply over the cap is not stored.
    cache.put("u1", "huge", "m", {"text": "y" * (CACHE_MAX_BYTES + 1)},
              3600)
    assert cache.get("u1", "huge") is None
    # Re-putting a key replaces its bytes, never double-counts.
    cache.put("u1", "k255", "m", {"text": "small"}, 3600)
    assert cache.get("u1", "k255")["payload"]["text"] == "small"
    assert cache._entries_bytes == sum(
        e["bytes"] for e in cache._entries.values())
    # Invalidate drops bytes too.
    cache.invalidate("u1")
    assert cache._entries_bytes == 0 and not cache._entries
    # Per-owner stats are LRU-bounded.
    for i in range(2000):
        cache.stats(f"owner{i}")
    assert len(cache._stats) <= 512


def test_text_direction_identical_to_reference_loop():
    from backend.distribution import text_direction

    ranges = ((0x0590, 0x05FF), (0x0600, 0x06FF), (0x0750, 0x077F),
              (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))

    def reference(text):
        rtl = ltr = 0
        for ch in (text or "")[:20000]:
            if not ch.isalpha():
                continue
            if any(lo <= ord(ch) <= hi for lo, hi in ranges):
                rtl += 1
            else:
                ltr += 1
        return "rtl" if rtl > ltr else "ltr"

    cases = ["", "123 !!!", "x" * 50_000, "اردو " * 10_000,
             "שלום עולם " * 3000, "e\u0301" * 10_000,
             "a" * 10_000 + "اردو" * 5000,
             "mixed اردو and english " * 1000]
    rng = random.Random(20)
    alphabet = "abcXYZ اردوשלום0123 !?\u0301\u064b"
    for _ in range(200):
        cases.append("".join(rng.choice(alphabet)
                             for _ in range(rng.randrange(0, 3000))))
    for case in cases:
        assert text_direction(case) == reference(case), repr(case[:60])
