"""FIX23 hunt — speed / performance / memory (fix round 23).

Measured interleaved/seeded on the throttled VM (medians; parallel
workers, so timings relative — counts/bytes exact): telling digest
with 5,000 pending measured ~300 ms in quiet hours (held rows
hydrated whole, quiet-window computed twice per row) and ~12.7 s
deliverable (every title/body re-scrubbed through ~160 secret
regexes on every 60 s poll); artifacts list ~244 ms for a 50-row
page of 2,000 x 50 KB (SQLite evaluated length(content) for every
match before LIMIT); RunStore kept every run ever mirrored and the
5 s Runs poll scanned/sorted all of them; artifact open re-parsed
two whole JSON stores (~9 MB / ~80-100 ms each at 2,000 entries)
on the event loop; prompt-variable regex backtracked
quadratically on unclosed placeholders (``{{a=`` x 8,000 = 32 KB
took ~13.6 s, x 20,000 did not finish in 60 s); fallback-chain
bench/pin registries grew for the process life. First load
unchanged 449,999 B gz (budget 455,000). No composer/chat-path or
CSS/JS change; owner speed/mobile protected.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta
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
        f"sqlite+aiosqlite:///{tmp_path / 'fix23.db'}")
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


def test_telling_digest_quiet_disabled_and_scrub_cache(
        tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend import telling
    from backend.models import User
    from backend.telling_models import TellingEvent

    noon = datetime(2026, 12, 19, 12, 0)
    night = datetime(2026, 12, 19, 23, 30)

    async def _seed():
        async with _session() as db:
            db.add(User(id="u1", username="owner", password_hash="x",
                        password_salt="y"))
            await db.commit()
            rows = [
                # id, source, importance, title
                ("t1", "job", "info", "Job done api_key=sekrit123"),
                ("t2", "reminder", "needs-you", "Drink water"),
                ("t3", "job", "urgent", "Disk full"),
                ("t4", "approval", "needs-you", "Approve delete"),
            ]
            for i, (tid, source, importance, title) in enumerate(rows):
                db.add(TellingEvent(
                    id=tid, user_id="u1", source=source,
                    importance=importance, title=title, body="b",
                    dedupe_key=f"k{i}", status="pending",
                    created_at=noon + timedelta(minutes=i),
                    updated_at=noon))
            await db.commit()

    asyncio.run(_seed())
    prefs = telling.validate_prefs({})

    async def _run():
        async with _session() as db:
            quiet = await telling.digest(
                db, user_id="u1", now=night, prefs=prefs, blob={})
            await db.commit()
            day = await telling.digest(
                db, user_id="u1", now=noon, prefs=prefs, blob={})
            await db.commit()
            again = await telling.digest(
                db, user_id="u1", now=noon, prefs=prefs, blob={})
            off_prefs = telling.validate_prefs({"enabled": False})
            statements, stop = _count_queries()
            try:
                off = await telling.digest(
                    db, user_id="u1", now=noon, prefs=off_prefs, blob={})
            finally:
                stop()
            return quiet, day, again, off, statements

    quiet, day, again, off, statements = asyncio.run(_run())
    # Quiet: only urgent hydrates/shows, the rest are a held count.
    assert [e["id"] for e in quiet["needs_you"]] == ["t3"]
    assert quiet["info"] == [] and quiet["held_count"] == 3
    assert quiet["counts"] == {"urgent": 1, "needs_you": 0,
                                "info": 0, "held": 3}
    assert quiet["fresh_count"] == 1 and quiet["quiet_now"] is True
    # Day: everything deliverable, rank order, secret scrubbed.
    assert [e["id"] for e in day["needs_you"]] == ["t3", "t2", "t4"]
    assert [e["id"] for e in day["info"]] == ["t1"]
    assert "sekrit123" not in day["info"][0]["title"]
    assert day["held_count"] == 0
    # Fresh marking landed in bulk: t3 was fresh at night, the
    # other three by day, none on the repeat poll (same session).
    assert day["fresh_count"] == 3
    assert again["fresh_count"] == 0
    # Telling off: silence without reading the queue at all.
    assert off["enabled"] is False
    assert off["needs_you"] == [] and off["info"] == []
    assert off["held_count"] == 0 and off["fresh_count"] == 0
    assert statements == []

    # Source-off filtering rides the query; held count excludes it.
    async def _source_off():
        async with _session() as db:
            p = telling.validate_prefs({"sources": {"job": False}})
            return await telling.digest(
                db, user_id="u1", now=night, prefs=p, blob={})

    payload = asyncio.run(_source_off())
    assert payload["needs_you"] == []       # urgent job telling off
    assert payload["held_count"] == 2       # reminder + approval

    # Fingerprint: stable while unchanged, moves with shown_count
    # marking, and reports a pending speak sentence.
    async def _fingerprint():
        async with _session() as db:
            etag1, speak1 = await telling.digest_fingerprint(
                db, "u1", prefs, {"voiceAutoSpeak": True}, noon)
            etag2, _ = await telling.digest_fingerprint(
                db, "u1", prefs, {"voiceAutoSpeak": True}, noon)
            _etag3, speak_quiet = await telling.digest_fingerprint(
                db, "u1", prefs, {"voiceAutoSpeak": True}, night)
            return etag1, etag2, speak1, speak_quiet

    etag1, etag2, speak1, speak_quiet = asyncio.run(_fingerprint())
    assert etag1 == etag2 and speak1 is True
    # Quiet + voice session but speak_urgent off: nothing speakable.
    assert speak_quiet is False

    # Scrub cache: same text, same scrubbed result, bounded.
    telling._scrub_cache.clear()
    first = telling._scrub_cached("token=abc123 hello")
    assert "abc123" not in first
    assert telling._scrub_cached("token=abc123 hello") == first
    assert len(telling._scrub_cache) == 1
    for i in range(telling._SCRUB_CACHE_MAX + 10):
        telling._scrub_cached(f"plain words {i}")
    assert len(telling._scrub_cache) <= telling._SCRUB_CACHE_MAX


def test_artifacts_list_page_first_sizes(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.api_routes.artifacts_routes import list_artifacts
    from backend.models import Artifact, ArtifactVersion, User

    async def _seed():
        async with _session() as db:
            db.add(User(id="u1", username="owner", password_hash="x",
                        password_salt="y"))
            await db.commit()
            base = datetime(2026, 12, 19, 12, 0)
            for i in range(5):
                db.add(Artifact(id=f"art-{i}", user_id="u1",
                                title=f"Doc {i}", type="doc",
                                created_at=base,
                                updated_at=base + timedelta(minutes=i)))
            # art-4: two versions, current is v2 (7 chars).
            db.add(ArtifactVersion(id="v4a", artifact_id="art-4",
                                   version=1, content="x" * 100,
                                   created_at=base))
            db.add(ArtifactVersion(id="v4b", artifact_id="art-4",
                                   version=2, content="y" * 7,
                                   created_at=base))
            db.add(ArtifactVersion(id="v3", artifact_id="art-3",
                                   version=1, content="z" * 3,
                                   created_at=base))
            # art-2 has no version: size 0.
            await db.commit()

    asyncio.run(_seed())
    user = SimpleNamespace(id="u1")

    async def _run():
        async with _session() as db:
            page = await list_artifacts(db=db, user=user, q="",
                                        limit=2, offset=0)
            rest = await list_artifacts(db=db, user=user, q="",
                                        limit=2, offset=2)
            search = await list_artifacts(
                db=db, user=user, q="yyyy", search_content=True)
            return page, rest, search

    page, rest, search = asyncio.run(_run())
    assert [a["id"] for a in page["artifacts"]] == ["art-4", "art-3"]
    assert [a["size_bytes"] for a in page["artifacts"]] == [7, 3]
    assert page["pagination"]["total"] == 5
    assert [a["id"] for a in rest["artifacts"]] == ["art-2", "art-1"]
    assert rest["artifacts"][0]["size_bytes"] == 0
    assert [a["id"] for a in search["artifacts"]] == ["art-4"]


def test_run_store_terminal_bound_keeps_live_and_newest():
    from backend.contracts import RunState, RunStore

    store = RunStore()
    store.MAX_TERMINAL = 10
    live = store.create(kind="agent", owner_id="u", title="live")
    live.transition(RunState.RUNNING)
    ids = []
    for i in range(25):
        record = store.create(kind="agent", owner_id="u",
                              title=f"run{i}")
        record.transition(RunState.RUNNING)
        record.transition(RunState.SUCCEEDED)
        ids.append(record.run_id)
    listed = store.list_for_owner("u")
    assert len(listed) == 11  # 10 newest terminal + the live run
    assert live.run_id in {r.run_id for r in listed}
    assert ids[-1] in {r.run_id for r in listed}
    assert ids[0] not in {r.run_id for r in listed}
    assert store.get(ids[0]) is None
    assert store.get(live.run_id) is live


def test_prompt_variables_linear_and_equivalent():
    from backend.prompt_variables import parse_variables, render_prompt

    cases = [
        ("hello {{name}}", [{"name": "name", "default": None,
                             "required": True}]),
        ("{{a=1}} {{a=2}} {{b}}",
         [{"name": "a", "default": "1", "required": False},
          {"name": "b", "default": None, "required": True}]),
        ("\\{{a}} {{a}}", [{"name": "a", "default": None,
                             "required": True}]),
        ("{{{a}}}", [{"name": "a", "default": None, "required": True}]),
        ("{{a={{b}}}}", [{"name": "a", "default": "{{b",
                           "required": False}]),
        ("{{ name}} {{1a}} {{a!}}", []),
        ("{{" + "a" * 65 + "}}", []),
    ]
    for body, expected in cases:
        assert parse_variables(body) == expected, body
    assert render_prompt("\\{{a}} {{a}} {{b=2}}", {"a": "V"}) == (
        "{{a}} V 2", [])
    assert render_prompt("{{a}} {{b}}", {}) == ("{{a}} {{b}}",
                                                ["a", "b"])
    # 51st variable's default stays undeclared (parse cap parity).
    body = "".join(f"{{{{v{i}=d{i}}}}}" for i in range(60))
    assert len(parse_variables(body)) == 50
    rendered, missing = render_prompt(body, {"v55": "X"})
    assert "X" in rendered and "v59" in missing
    # The quadratic case: unclosed placeholders inside the 100 KB
    # body cap. Old regex did not finish 20,000 in 60 s.
    started = time.perf_counter()
    assert parse_variables("{{a=" * 20000) == []
    assert render_prompt("{{a=" * 20000, {})[1] == []
    assert time.perf_counter() - started < 5.0


def test_json_store_parsed_cache(tmp_path, monkeypatch):
    from backend import json_store
    from backend.artifact_render_check import load_render_check, save_render_check

    store = tmp_path / "render.json"
    monkeypatch.setenv("SANGAM_ARTIFACT_RENDER_CHECK_STORE", str(store))
    json_store._parsed_cache.clear()
    json_store._parsed_cache_bytes = 0

    assert load_render_check("art-1") is None
    save_render_check("art-1", 1, {"done": True, "verdict": "pass",
                                   "rounds": 1, "failing_rules": [],
                                   "report": {"counts": {}}})
    record = load_render_check("art-1")
    assert record["verdict"] == "pass"
    # Cached parse: second read is the same generation, and the
    # handed-out copy cannot poison the cache.
    record["verdict"] = "mutated"
    assert load_render_check("art-1")["verdict"] == "pass"
    assert len(json_store._parsed_cache) == 1
    # A write publishes a new inode: never the stale generation.
    save_render_check("art-1", 2, {"done": False, "verdict": "fail",
                                   "rounds": 3, "failing_rules": ["x"],
                                   "report": {"counts": {}}})
    assert load_render_check("art-1")["version"] == 2
    # Corrupt store reads as empty and is not cached over a repair.
    store.write_text("{not json", encoding="utf-8")
    assert load_render_check("art-1") is None
    store.write_text(json.dumps({"version": 1, "artifacts": {
        "art-9": {"version": 1, "verdict": "pass"}}}),
        encoding="utf-8")
    assert load_render_check("art-9")["verdict"] == "pass"


def test_fallback_chain_state_maps_bounded():
    from backend.providers.fallback_chain import _STATE_MAP_MAX, FallbackChain

    chain = FallbackChain()
    chain.configure(["a", "b"])
    for i in range(_STATE_MAP_MAX + 50):
        chain.pin_session(f"s{i}", "a")
        chain.record_connection_terminal("u", "a", f"conn{i}", "auth")
        chain.record_model_lockout("u", "a", f"conn{i}", "m", "locked")
    assert len(chain._pins) == _STATE_MAP_MAX
    assert len(chain._connection_terminals) == _STATE_MAP_MAX
    assert len(chain._model_lockouts) == _STATE_MAP_MAX
    assert chain.pinned_provider("s0") is None       # oldest evicted
    newest = f"s{_STATE_MAP_MAX + 49}"
    assert chain.pinned_provider(newest) == "a"
    # Recency: touching a pin protects it from the next eviction.
    survivor = f"s{_STATE_MAP_MAX - 1}"
    assert chain.pinned_provider(survivor) == "a"
    chain.pin_session("fresh", "b")
    assert chain.pinned_provider(survivor) == "a"
    assert chain.pinned_provider("fresh") == "b"
