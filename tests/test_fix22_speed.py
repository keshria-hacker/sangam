"""FIX22 hunt — speed / performance / memory (fix round 22).

Measured interleaved old-vs-new on the throttled VM (median of 6,
seeded probes; timings relative under parallel workers, query and
byte counts exact): blind summary/weighted hydrated every vote
whole (20,000 votes, 200-char prompts) ~519/~557 -> ~22/~40 ms
with grouped counts + one SQL decay aggregate; get_db_keys
hydrated every pool row whole (2,000 keys) ~32 -> ~19 ms with
light-column chosen selection, and the catalogue/status
fingerprints now hash chosen ciphertext instead of decrypting a
key per provider (~0.19 ms per Fernet decrypt) to earn a cache
hit; weekly recap hauled every run of the week into dicts
(20,000 runs) ~427 -> ~71 ms with grouped aggregates; kb_status
materialised every own file as a dict and walked it five times
(20,000 files) ~175 -> ~130 ms single-pass (streaming measured
slower and was rejected); the 30 s settings poll parsed +
migrated + canonical-serialised the whole blob to earn its 304
(0.45 ms at the 100 KB cap) and now answers 304 from a raw-blob
hash (0.10 ms) before any of that work; quota snapshots were
unbounded per (account, provider) and are now a 512-entry LRU.
Analytics SQL aggregation was prototyped and REJECTED: SQLite
re-parses the properties blob per json_* call, so both the
grouped aggregate and extract-once streaming measured slower
than the Python json.loads fold interleaved — that fold stays.
First load unchanged 449,803 B gz (budget 455,000). Owner
speed/mobile protected: no composer/chat-path or CSS/JS change.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import os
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
        f"sqlite+aiosqlite:///{tmp_path / 'fix22.db'}")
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


def test_blind_preferences_sql_aggregates(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.model_routing import (
        _blind_preferences_summary,
        _blind_preferences_weighted,
    )
    from backend.models import BlindPreference, User

    now = datetime.now(UTC).replace(tzinfo=None)

    async def _seed():
        async with _session() as db:
            db.add(User(id="u1", username="owner", password_hash="x",
                        password_salt="y"))
            db.add(User(id="other", username="other", password_hash="x",
                        password_salt="y"))
            await db.commit()
            rows = [
                # winner, loser, age_days
                ("m1", "m2", 0), ("m1", "m2", 30), ("m2", "m1", 60),
                ("m1", "m1", 0),          # self-vote: win+loss, 2 votes
                ("m3", "m1", -5),         # future: age clamps to 0
            ]
            for i, (winner, loser, age) in enumerate(rows):
                db.add(BlindPreference(
                    id=f"b{i}", user_id="u1", prompt="p" * 200,
                    winner_model=winner, loser_model=loser,
                    models_compared="[]",
                    created_at=now - timedelta(days=age)))
            db.add(BlindPreference(
                id="bx", user_id="other", prompt="p",
                winner_model="m9", loser_model="m1",
                models_compared="[]", created_at=now))
            await db.commit()

    asyncio.run(_seed())

    async def _run():
        async with _session() as db:
            statements, stop = _count_queries()
            try:
                summary = await _blind_preferences_summary(db, "u1")
                weighted = await _blind_preferences_weighted(db, "u1")
            finally:
                stop()
            return summary, weighted, statements

    summary, weighted, statements = asyncio.run(_run())
    assert summary == {"top_model": "m1", "wins": 3, "losses": 3,
                       "total_blind_votes": 5}
    # m1: wins 1 + 0.5 + 1(self) ; losses 0.25 + 1(self) + 1(future m3)
    assert weighted["m1"]["votes"] == 6
    assert abs(weighted["m1"]["weighted_wins"] - 2.5) < 0.01
    assert abs(weighted["m1"]["weighted_losses"] - 2.25) < 0.01
    assert weighted["m2"]["votes"] == 3
    assert abs(weighted["m2"]["weighted_wins"] - 0.25) < 0.01
    assert abs(weighted["m2"]["weighted_losses"] - 1.5) < 0.01
    assert weighted["m3"] == {"weighted_wins": 1.0,
                              "weighted_losses": 0.0, "votes": 1}
    assert "m9" not in weighted
    # Grouped counts + one decay aggregate; prompt never selected.
    assert len(statements) == 3
    assert all("prompt" not in s for s in statements)


def test_provider_key_chosen_light_and_ciphertext_fingerprint(
        tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.models import ProviderKey, User
    from backend.providers.key_resolver import (
        chosen_key_ciphertexts,
        get_db_keys,
        list_linked_providers,
    )

    async def _seed():
        async with _session() as db:
            db.add(User(id="u1", username="owner", password_hash="x",
                        password_salt="y"))
            await db.commit()

            def key(kid, pid, plaintext, **kw):
                row = ProviderKey(id=kid, provider_id=pid, user_id="u1",
                                  label="x", **kw)
                row.api_key = plaintext
                return row

            # Healthy lower-priority row beats benched primary.
            db.add(key("k1", "groq", "sk-benched-key-0001", priority=0,
                       terminal_reason="auth"))
            db.add(key("k2", "groq", "sk-healthy-key-0002", priority=5))
            # All benched: primary still reported (linked honesty).
            db.add(key("k3", "openai", "sk-primary-key-0003", priority=0,
                       enabled=False))
            db.add(key("k4", "openai", "sk-second-key-00004", priority=1,
                       enabled=False))
            # Corrupt chosen ciphertext: omitted from keys/linked.
            corrupt = ProviderKey(id="k5", provider_id="mistral",
                                  user_id="u1", label="x")
            corrupt.api_key_encrypted = b"not-a-fernet-token"
            db.add(corrupt)
            # Empty key: encrypts to b"" and is omitted.
            db.add(key("k6", "deepseek", ""))
            await db.commit()

    asyncio.run(_seed())

    async def _run():
        async with _session() as db:
            statements, stop = _count_queries()
            try:
                keys = await get_db_keys(db, user_id="u1")
                ciphertexts = await chosen_key_ciphertexts(
                    db, user_id="u1")
                linked = await list_linked_providers(db, user_id="u1")
            finally:
                stop()
            return keys, ciphertexts, linked, statements

    keys, ciphertexts, linked, statements = asyncio.run(_run())
    assert keys == {"groq": "sk-healthy-key-0002",
                    "openai": "sk-primary-key-0003"}
    assert set(ciphertexts) == {"groq", "openai", "mistral", "deepseek"}
    assert ciphertexts["deepseek"] == b""
    assert ciphertexts["mistral"] == b"not-a-fernet-token"
    assert "groq" in linked and "openai" in linked
    assert "mistral" not in linked and "deepseek" not in linked
    # Light selection never hauls label/blob for non-chosen rows:
    # the selection query names ordering columns only.
    selection = [s for s in statements if "priority" in s]
    assert selection and all(
        "api_key_encrypted" not in s and "label" not in s
        for s in selection)


def test_weekly_recap_sql_aggregates(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.ambient_ops import weekly_recap
    from backend.api_routes.ambient_routes import weekly_recap_route
    from backend.hooks import AgentApproval
    from backend.models import AgentRun, User

    now = datetime.now(UTC).replace(tzinfo=None)

    async def _seed():
        async with _session() as db:
            db.add(User(id="u1", username="owner", password_hash="x",
                        password_salt="y"))
            await db.commit()
            runs = [
                # id, status, kind, model, tokens, cost, steps, age_h
                ("r1", "done", "agent", "m1", 100, 0.5,
                 '[{"a":1},{"b":2}]', 1),
                ("r2", "done", "code", "m2", -5, -1.0, "{corrupt", 2),
                ("r3", "", "", None, 50, 0.25, '{"a":1}', 26),
                ("r4", "failed", "agent", "m1", 10, 0.0,
                 '[{"a":1},{"b":2},{"c":3}]', 50),
                ("r5", "done", "agent", "m9", 999, 9.0, "[]", 24 * 30),
            ]
            for rid, status, kind, model, tokens, cost, steps, age in runs:
                db.add(AgentRun(
                    id=rid, user_id="u1", kind=kind, title=f"Run {rid}",
                    model=model, status=status, tokens=tokens,
                    cost_usd=cost, steps_json=steps, error=None,
                    created_at=now - timedelta(hours=age)))
            for i, status in enumerate(
                    ["approved", "denied", "pending", "pending"]):
                db.add(AgentApproval(
                    id=f"a{i}", run_id="r1", tool="t", args_json="{}",
                    status=status, created_at=now - timedelta(hours=1)))
            await db.commit()

    asyncio.run(_seed())

    async def _run():
        async with _session() as db:
            return await weekly_recap_route(
                db=db, user=SimpleNamespace(id="u1"))

    recap = asyncio.run(_run())
    reference = weekly_recap(
        runs=[
            {"status": "done", "kind": "agent", "model": "m1",
             "title": "Run r1", "tokens": 100, "cost_usd": 0.5,
             "steps": 2, "created_at": now - timedelta(hours=1)},
            {"status": "done", "kind": "code", "model": "m2",
             "title": "Run r2", "tokens": -5, "cost_usd": -1.0,
             "steps": 0, "created_at": now - timedelta(hours=2)},
            {"status": "", "kind": "", "model": None,
             "title": "Run r3", "tokens": 50, "cost_usd": 0.25,
             "steps": 0, "created_at": now - timedelta(hours=26)},
            {"status": "failed", "kind": "agent", "model": "m1",
             "title": "Run r4", "tokens": 10, "cost_usd": 0.0,
             "steps": 3, "created_at": now - timedelta(hours=50)},
        ],
        approvals=[{"status": s, "created_at": now}
                   for s in ("approved", "denied", "pending", "pending")],
        chats=0, messages=0)
    for field in ("window_days", "runs", "runs_by_status",
                  "runs_by_kind", "tokens", "cost_usd",
                  "approvals_decided", "approvals_pending", "chats",
                  "messages", "busiest_day", "top_model", "longest_run"):
        assert recap[field] == reference[field], field


def test_weekly_recap_ties_earliest_regardless_of_input_order():
    # P51B97-G: the pure fold broke busiest-day/top-model/
    # longest ties by list order while the SQL route breaks
    # them by earliest run, so the same rows disagreed (and
    # the SQL comparison above flaked by time of day).
    from backend.ambient_ops import weekly_recap

    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    runs = [
        {"status": "done", "kind": "agent", "model": "m1",
         "title": "early", "tokens": 1, "cost_usd": 0.0,
         "steps": 2, "created_at": now - timedelta(days=2)},
        {"status": "done", "kind": "agent", "model": "m2",
         "title": "late", "tokens": 1, "cost_usd": 0.0,
         "steps": 2, "created_at": now - timedelta(days=1)},
    ]
    for ordered in (runs, list(reversed(runs))):
        recap = weekly_recap(runs=ordered, approvals=[],
                             chats=0, messages=0, now=now)
        assert recap["busiest_day"] == {"date": "2026-12-20",
                                        "runs": 1}
        assert recap["top_model"] == {"model": "m1", "runs": 1}
        assert recap["longest_run"]["title"] == "early"

def test_kb_status_single_pass(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend import rag
    from backend.api_routes.knowledge_routes import kb_status
    from backend.models import UploadedFile, User

    monkeypatch.setattr(rag, "chunk_index_summary", lambda: {
        "counts": {"f1": 3, "f3": 0, "f4": 2, "foreign": 99},
        "outdated": {"f1", "f2", "foreign"},
    })

    async def _seed():
        async with _session() as db:
            db.add(User(id="u1", username="owner", password_hash="x",
                        password_salt="y"))
            await db.commit()
            for fid, text in [("f1", "hello"), ("f2", "world"),
                              ("f3", ""), ("f4", "again")]:
                db.add(UploadedFile(
                    id=fid, owner_id="u1", filename=f"{fid}.txt",
                    stored_path="/tmp/x", extension="txt",
                    extracted_text=text, deletion_pending=False))
            db.add(UploadedFile(
                id="f5", owner_id="u1", filename="gone.txt",
                stored_path="/tmp/x", extension="txt",
                extracted_text="bye", deletion_pending=True))
            await db.commit()

    asyncio.run(_seed())

    async def _run():
        async with _session() as db:
            return await kb_status(db=db, user=SimpleNamespace(id="u1"))

    out = asyncio.run(_run())
    assert out["files"] == 4
    assert out["indexed_files"] == 2
    assert out["total_chunks"] == 5
    assert out["unindexed_count"] == 1
    assert out["unindexed_files"] == [
        {"file_id": "f2", "filename": "f2.txt", "chunks": 0,
         "has_text": True}]
    assert out["outdated_files"] == 2
    assert {f["file_id"] for f in out["outdated"]} == {"f1", "f2"}


def test_quota_store_bounded_lru():
    from backend.providers import quota_telemetry as qt

    qt.clear_quota_telemetry()
    try:
        for i in range(qt._STORE_MAX + 50):
            qt.record_snapshot(f"u{i}", "groq", {"requests": None},
                               source="test", now=float(i))
        assert len(qt._store) == qt._STORE_MAX
        assert ("u0", "groq") not in qt._store
        # Refreshing recency protects an entry from eviction.
        survivor = next(iter(qt._store))
        qt.record_snapshot(survivor[0], survivor[1],
                           {"requests": None}, source="test", now=9999.0)
        qt.record_snapshot("new-user", "groq", {"requests": None},
                           source="test", now=10000.0)
        assert survivor in qt._store
        assert len(qt._store) == qt._STORE_MAX
    finally:
        qt.clear_quota_telemetry()


def test_settings_poll_raw_fingerprint_304(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.api_routes.settings_routes import get_user_settings
    from backend.models import User, UserPreference
    from backend.schema_migration import migrate_settings

    migrated, _report = migrate_settings({"customCss": "x" * 5000})
    raw = json.dumps(migrated)
    etag = '"' + hashlib.sha256(raw.encode()).hexdigest()[:32] + '"'

    async def _seed():
        async with _session() as db:
            db.add(User(id="u1", username="owner", password_hash="x",
                        password_salt="y"))
            await db.commit()
            db.add(UserPreference(user_id="u1", settings_json=raw))
            await db.commit()

    asyncio.run(_seed())
    user = SimpleNamespace(id="u1")

    async def _run():
        async with _session() as db:
            request = SimpleNamespace(
                headers={"x-sangam-if-none-match": etag})
            unchanged = await get_user_settings(
                db=db, user=user, request=request)
            fresh = await get_user_settings(
                db=db, user=user,
                request=SimpleNamespace(headers={}))
            direct = await get_user_settings(db=db, user=user)
            return unchanged, fresh, direct

    unchanged, fresh, direct = asyncio.run(_run())
    assert unchanged.status_code == 304
    assert unchanged.headers["etag"] == etag
    assert fresh.status_code == 200
    assert fresh.headers["etag"] == etag
    assert json.loads(fresh.body)["settings"]["customCss"] == "x" * 5000
    assert direct["settings"]["customCss"] == "x" * 5000
    assert direct["migrated"] is False
