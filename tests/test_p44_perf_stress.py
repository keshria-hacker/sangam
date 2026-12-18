"""Phase 44 P44-PERF-STRESS: crew conditional poll, one-serialisation
conditional answers, static gzip cache under concurrency.

- The Runs tab polled a running crew's detail every 5 s and shipped
  every worker's result + captured diff each time, re-rendering (and
  churning review-note drafts/focus) even when nothing had changed,
  and stacked polls on links slower than the tick. The endpoint now
  revalidates by ETag (304/0 B unchanged), the tab keeps its render
  on 304, and the poll is single-flight (explicit loads still run).
- conditional_json serialised every poll payload twice (canonical
  dumps for the ETag, then JSONResponse dumps for the body),
  including on 304s. The canonical bytes are now the wire bytes:
  one dumps, hash them, serve them (~34% less CPU per answer,
  interleaved; ETag values changed, clients hold them opaquely).
- The static gzip cache was unlocked: concurrent cold requests for
  one file each compressed it and each added its bytes to the
  accounting (measured 8 threads x 80 files: 1.9-2.9 MB accounted
  for 0.85 MB held), so the 16 MB bound evicted early and warm
  reloads re-paid level-9 compression. One compressor per file now;
  waiters share the result and accounting is exact.
- Ops strip (15 s): single-flight, identical rounded render not
  repainted.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import math
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _request(etag=None):
    headers = {}
    if etag:
        headers["x-sangam-if-none-match"] = etag
    return SimpleNamespace(headers=headers)


# --- conditional_json: one serialisation, exact representation -----

def test_conditional_json_serves_the_bytes_it_hashed():
    from backend.conditional_json import conditional_json

    payload = {"z": [1, 2], "a": {"nested": "हिंदी text"}, "m": None}
    res = conditional_json(_request(), payload)
    assert res.status_code == 200
    assert res.media_type == "application/json"
    assert res.headers["cache-control"] == "private, no-cache"
    # Body is the canonical form: sorted keys, compact, non-ASCII
    # unescaped (as JSONResponse sent it), and the ETag is the hash
    # of exactly those bytes.
    assert res.body == json.dumps(
        payload, sort_keys=True, ensure_ascii=False,
        separators=(",", ":")).encode()
    assert "हिंदी".encode() in res.body
    assert res.headers["etag"] == '"' + hashlib.sha256(
        res.body).hexdigest()[:32] + '"'
    assert json.loads(res.body) == payload
    # Insertion order does not matter: same content, same validator.
    reordered = {"m": None, "a": {"nested": "हिंदी text"}, "z": [1, 2]}
    again = conditional_json(_request(res.headers["etag"]), reordered)
    assert again.status_code == 304
    assert again.body == b""
    # Changed content: full body, different validator.
    changed = conditional_json(
        _request(res.headers["etag"]), {**payload, "m": 1})
    assert changed.status_code == 200
    assert changed.headers["etag"] != res.headers["etag"]
    # Direct callers still get the plain dict, untouched.
    assert conditional_json(None, payload) is payload


def test_conditional_json_stress_bounds():
    from backend.conditional_json import conditional_json

    # Huge payload: still one exact validator, 304 ships nothing.
    huge = {"workers": [{"result": "x" * 5000, "i": i}
                        for i in range(200)]}
    res = conditional_json(_request(), huge)
    assert len(res.body) > 1_000_000
    assert conditional_json(
        _request(res.headers["etag"]), huge).status_code == 304
    # NaN was refused by JSONResponse before (allow_nan=False) and
    # still is — never emitted as invalid JSON.
    with pytest.raises(ValueError):
        conditional_json(_request(), {"v": math.nan})
    # Non-serialisable values fail loudly, as the old body dumps did.
    with pytest.raises(TypeError):
        conditional_json(_request(), {"v": object()})


# --- crew detail: conditional 5 s poll ------------------------------

async def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.models import User

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p44-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    from backend.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        db.add(User(id="u1", username="u1", password_salt="s",
                    password_hash="h"))
        await db.commit()


def test_crew_detail_poll_is_conditional(tmp_path, monkeypatch):
    asyncio.run(_crew_detail(tmp_path, monkeypatch))


async def _crew_detail(tmp_path, monkeypatch):
    from backend.api_routes.crew_routes import get_crew_run
    from backend.crew import CrewRun
    from backend.database import AsyncSessionLocal
    from fastapi import HTTPException

    await _setup_db(tmp_path, monkeypatch)
    workers = [{
        "id": f"w{i}", "index": i, "subtask": f"task {i}",
        "status": "done", "result": "result text " * 200,
        "diff": {"files": ["a.py"], "diff": "+line\n" * 400,
                 "truncated": False},
        "review_notes": [], "reruns": 0,
    } for i in range(4)]
    async with AsyncSessionLocal() as db:
        db.add(CrewRun(
            id="crew1", user_id="u1", coordinator_run_id="r0",
            repo=str(tmp_path), task="t", status="running",
            workers_json=json.dumps(workers), tokens=10, cost_usd=0.1))
        await db.commit()

    user = SimpleNamespace(id="u1")
    first = await get_crew_run("crew1", request=_request(), user=user)
    assert first.status_code == 200
    assert len(first.body) > 20_000  # results + diffs ride along
    etag = first.headers["etag"]
    # Unchanged poll: 304, no body shipped.
    again = await get_crew_run("crew1", request=_request(etag),
                               user=user)
    assert again.status_code == 304
    assert again.body == b""
    # A worker transition changes the validator and ships the body.
    async with AsyncSessionLocal() as db:
        row = await db.get(CrewRun, "crew1")
        row.status = "done"
        await db.commit()
    changed = await get_crew_run("crew1", request=_request(etag),
                                 user=user)
    assert changed.status_code == 200
    assert changed.headers["etag"] != etag
    assert json.loads(changed.body)["status"] == "done"
    # Direct (non-HTTP) callers keep the plain dict.
    plain = await get_crew_run("crew1", request=None, user=user)
    assert isinstance(plain, dict) and plain["id"] == "crew1"
    # Huge/unknown ids and another owner's crew: plain 404, no leak.
    with pytest.raises(HTTPException) as exc:
        await get_crew_run("x" * 100_000, request=_request(), user=user)
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        await get_crew_run("crew1", request=_request(),
                           user=SimpleNamespace(id="someone-else"))
    assert exc.value.status_code == 404


def test_runs_tab_poll_wiring():
    runs = (FRONTEND / "js/features/runs/runs.js").read_text(
        encoding="utf-8")
    # Crew detail: per-crew ETag, 304 keeps the render, poll
    # single-flight while explicit loads still run.
    assert "view.crewEtagId === crewId" in runs
    assert "if (res.status === 304) return; // unchanged" in runs
    assert "if (view.crewDetailInFlight) return;" in runs
    assert "view.crewDetailInFlight -= 1" in runs
    # Ops strip: single-flight + identical render not repainted.
    assert "strip.dataset.opsInFlight" in runs
    assert "strip.dataset.opsHtml !== html" in runs


# --- static gzip cache: exactly-once compression, exact accounting --

def test_static_gzip_cache_concurrent_cold_load():
    from backend import frontend_static as fs

    files = [p.relative_to(fs.FRONTEND_DIR).as_posix()
             for p in sorted(fs.FRONTEND_DIR.rglob("*.js"))
             if p.stat().st_size >= 1024][:40]
    assert len(files) == 40
    with fs._gzip_lock:
        fs._gzip_cache.clear()
        fs._gzip_cache_bytes = 0
    barrier = threading.Barrier(8)
    bodies: dict[str, set[bytes]] = {rel: set() for rel in files}
    errors: list[BaseException] = []

    def work():
        try:
            barrier.wait(timeout=30)
            for rel in files:
                res = fs.static_file_response(
                    rel, accept_encoding="gzip")
                bodies[rel].add(res.body)
        except BaseException as exc:  # noqa: BLE001 — reported below
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not errors, errors
    # Every concurrent answer for a file is byte-identical gzip of
    # the served form of the file on disk (FIX4-SPEED: JS comments
    # are stripped on serve; source keeps them).
    for rel in files:
        assert len(bodies[rel]) == 1, rel
        raw = (fs.FRONTEND_DIR / rel).read_bytes()
        assert gzip.decompress(next(iter(bodies[rel]))) == \
            fs.strip_js_comments(raw)
    # Accounting is exact: no double-counted bytes, bound honoured,
    # nothing left in flight.
    with fs._gzip_lock:
        actual = sum(len(v[2]) for v in fs._gzip_cache.values())
        assert fs._gzip_cache_bytes == actual
        assert fs._gzip_cache_bytes <= fs._GZIP_CACHE_MAX_BYTES
        assert not fs._gzip_inflight
        assert len(fs._gzip_cache) == len(files)


def test_static_gzip_cache_failure_releases_waiters(tmp_path,
                                                     monkeypatch):
    from backend import frontend_static as fs

    # A file that vanishes mid-compress: the compressor raises, the
    # in-flight marker is released, and a later call can retry
    # (no wedged waiter, no leaked accounting).
    ghost = tmp_path / "ghost.js"
    ghost.write_text("x" * 4096, encoding="utf-8")
    stat = ghost.stat()
    ghost.unlink()
    with pytest.raises(OSError):
        fs._compressed(ghost, stat.st_mtime_ns, stat.st_size)
    with fs._gzip_lock:
        assert str(ghost) not in fs._gzip_inflight
        assert str(ghost) not in fs._gzip_cache
    ghost.write_text("y" * 4096, encoding="utf-8")
    stat = ghost.stat()
    body = fs._compressed(ghost, stat.st_mtime_ns, stat.st_size)
    assert gzip.decompress(body) == b"y" * 4096
