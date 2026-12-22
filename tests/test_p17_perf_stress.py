"""Phase 17 P17-PERF-STRESS: measured margins + honest edge failures.

Profiled first (seeded, CPU medians; full table in
docs/planning/phase17/P17-PERF-STRESS.md):

- Calendar search resolved every match by walking a recurring series
  from its first day: one daily series since 2016 = 17.8 ms, 200 of
  them in one search = 3.8 s. A daily series older than the 20,000
  step cap (~54 years) silently resolved to a decades-past date.
- kb-status re-scanned the whole vector index per call (30k chunks
  = 908 ms); a $in-filtered scan was SLOWER when the caller owns
  most files (2,457 ms), so the win is a mutation-invalidated cache
  guarded by collection.count() (3.6 ms).
- Memory ranked search (scope=all) ran 3 recalls per page: project
  with no project_id provably returns [], chat with no chat_id
  returns exactly the personal set. 3 recalls -> 1 (2 with a project).
- Analytics scan is JSON-parse-bound; guarded SQL aggregation was
  measured again and still not landed (corrupt-row semantics).
  Extract-once aggregation is the identical-semantics win taken.
- Redaction regexes were quadratic: the e-mail pattern took 3.4 s
  on a 50k-char run with no @ (it runs on every log record), the
  phone pattern 1.3 s on digit groups; memory/defense shared the
  e-mail pattern (3.1 s retain-time scan).
- Document edit inflated zip members unbounded: a 49 KB docx
  declaring 50 MB of XML was parsed whole (body cap is 8 MiB, so a
  crafted file could declare gigabytes).
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import time
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")
os.environ.setdefault("SANGAM_MOCK_PROVIDER", "1")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


# --- 1. Calendar arithmetic skip-ahead ------------------------------------

def _ev(start, rule=None, tz="Asia/Kolkata", hours=1):
    from backend.calendar_events import CalendarEvent

    ev = CalendarEvent()
    ev.id = "x" * 12
    ev.starts_at = start
    ev.ends_at = start + timedelta(hours=hours)
    ev.timezone = tz
    ev.recurrence_json = json.dumps(rule) if rule else None
    return ev


_NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
_CAL_CASES = [
    (datetime(2016, 1, 1, 4, 30), {"freq": "daily", "interval": 1}),
    (datetime(2016, 1, 1, 4, 30), {"freq": "daily", "interval": 3}),
    (datetime(2016, 1, 1, 4, 30),
     {"freq": "daily", "interval": 1, "until": "2018-12-31"}),
    (datetime(2024, 1, 1, 4, 30),
     {"freq": "daily", "interval": 1, "count": 1000}),
    (datetime(2020, 1, 1, 4, 30),
     {"freq": "daily", "interval": 2, "count": 500}),
    (datetime(2016, 1, 6, 4, 30),
     {"freq": "weekly", "interval": 1, "by_weekday": [0, 2, 4]}),
    (datetime(2016, 1, 6, 4, 30),
     {"freq": "weekly", "interval": 2, "by_weekday": [1, 3]}),
    (datetime(2019, 3, 4, 4, 30),
     {"freq": "weekly", "interval": 1, "by_weekday": [0], "count": 300}),
    (datetime(2019, 3, 4, 4, 30),
     {"freq": "weekly", "interval": 1, "by_weekday": [0, 5],
      "until": "2021-06-30"}),
    (datetime(2000, 1, 31, 4, 30), {"freq": "monthly", "interval": 1}),
    (datetime(1992, 2, 29, 4, 30), {"freq": "yearly", "interval": 1}),
    (datetime(2026, 12, 20, 4, 30), {"freq": "daily", "interval": 1}),
    (datetime(2020, 5, 1, 4, 30), None),
]


def test_calendar_skip_matches_step_by_step(monkeypatch):
    """Skip-ahead (default) == walking every step (kill switch off),
    for next/last resolution and window expansion, incl. exdates."""
    from backend.calendar_events import expand_event, next_or_last_occurrence

    exdate_rule = {"freq": "daily", "interval": 1, "exdates": [
        "2026-12-14T04:30:00Z", "2026-12-15T04:30:00Z",
        "2026-12-16T04:30:00Z"]}
    finished_excepted = {"freq": "daily", "interval": 1,
                         "until": "2018-12-31", "exdates": [
                             "2018-12-31T04:30:00Z",
                             "2018-12-30T04:30:00Z"]}
    cases = [*_CAL_CASES,
             (datetime(2016, 1, 1, 4, 30), exdate_rule),
             (datetime(2016, 1, 1, 4, 30), finished_excepted)]
    for tz in ("Asia/Kolkata", "America/New_York", "UTC"):
        for start, rule in cases:
            ev = _ev(start, rule, tz=tz)
            monkeypatch.setenv("SANGAM_CALENDAR_SKIP", "0")
            want_next = next_or_last_occurrence(ev, _NOW)
            want_expand = expand_event(ev, _NOW, _NOW + timedelta(days=30))
            monkeypatch.delenv("SANGAM_CALENDAR_SKIP")
            got_next = next_or_last_occurrence(ev, _NOW)
            got_expand = expand_event(ev, _NOW, _NOW + timedelta(days=30))
            assert got_next == want_next, (tz, start, rule)
            assert [o["occurrence_start"] for o in got_expand] == \
                [o["occurrence_start"] for o in want_expand], (tz, start, rule)


def test_calendar_very_old_daily_series_resolves_to_next_not_cap():
    """Pre-fix: a daily series since 1900 hit the 20,000-step cap and
    resolved to 1954 (shown as its 'next/last' occurrence)."""
    from backend.calendar_events import next_or_last_occurrence

    ev = _ev(datetime(1900, 1, 1, 4, 30), {"freq": "daily", "interval": 1})
    occ = next_or_last_occurrence(ev, _NOW)
    assert occ is not None
    assert occ[0] >= _NOW - timedelta(hours=1)
    assert occ[0] < _NOW + timedelta(days=1)


def test_calendar_search_scale_resolve_is_fast():
    from backend.calendar_events import next_or_last_occurrence

    matches = [_ev(datetime(2016, 1, 1, 4, 30),
                   {"freq": "daily", "interval": 1}) for _ in range(200)]
    t0 = time.process_time()
    for ev in matches:
        assert next_or_last_occurrence(ev, _NOW) is not None
    assert time.process_time() - t0 < 1.0  # was ~3.8 s


# --- 2. kb-status chunk-count cache ---------------------------------------

class _FakeCollection:
    def __init__(self, metas):
        self.metas = metas
        self.get_calls = 0

    def count(self):
        return len(self.metas)

    def get(self, include=None, limit=1000, offset=0, where=None):  # noqa: ARG002 — Chroma-shaped fake
        self.get_calls += 1
        page = self.metas[offset:offset + limit]
        return {"metadatas": page}

    def delete(self, where=None):
        fid = (where or {}).get("file_id")
        self.metas = [m for m in self.metas if m.get("file_id") != fid]


def test_kb_counts_cached_until_mutation_or_count_change(monkeypatch):
    from backend import rag

    fake = _FakeCollection([{"file_id": "a"}] * 3 + [{"file_id": "b"}])
    monkeypatch.setattr(rag, "_get_collection", lambda: fake)
    monkeypatch.delenv("SANGAM_KB_COUNTS_CACHE", raising=False)
    rag._reset_chunk_counts_cache_for_testing()
    assert rag.list_chunk_file_ids() == {"a": 3, "b": 1}
    calls = fake.get_calls
    assert rag.list_chunk_file_ids() == {"a": 3, "b": 1}
    assert fake.get_calls == calls  # served from cache, no rescan
    # External change (count moved) invalidates.
    fake.metas.append({"file_id": "b"})
    assert rag.list_chunk_file_ids() == {"a": 3, "b": 2}
    # In-process mutation invalidates even at the same total.
    assert rag.delete_document_chunks("a") is True
    fake.metas.extend([{"file_id": "c"}] * 3)  # total back to 5
    assert rag.list_chunk_file_ids() == {"b": 2, "c": 3}
    # Kill switch: every call rescans.
    monkeypatch.setenv("SANGAM_KB_COUNTS_CACHE", "0")
    calls = fake.get_calls
    rag.list_chunk_file_ids()
    rag.list_chunk_file_ids()
    assert fake.get_calls > calls + 1
    rag._reset_chunk_counts_cache_for_testing()


def test_kb_counts_unreachable_still_none(monkeypatch):
    from backend import rag

    def boom():
        raise RuntimeError("store down")

    monkeypatch.setattr(rag, "_get_collection", boom)
    rag._reset_chunk_counts_cache_for_testing()
    assert rag.list_chunk_file_ids() is None


# --- 3. Memory ranked search: no provably-empty/duplicate recalls ---------

def _client(tmp_path, monkeypatch):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p17.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def test_memory_search_all_scope_skips_empty_and_duplicate_recalls(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    resp = client.post("/api/auth/register", json={
        "username": "p17_user", "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}
    from backend.api_routes import memory_routes
    from backend.memory.models import MemoryRecord

    ranked = [MemoryRecord(id=f"m{i}", content=f"ranked {i}",
                           score=1.0 - i / 100) for i in range(12)]
    scopes: list[str] = []

    async def fake_recall(query, top_k=3, scope="personal", **kwargs):
        scopes.append(scope)
        return ranked[:top_k]

    monkeypatch.setattr(memory_routes, "recall", fake_recall)
    page = client.get("/api/memory", headers=headers, params={
        "q": "ranked", "limit": 5, "offset": 5})  # scope=all default
    assert page.status_code == 200, page.text
    assert [r["id"] for r in page.json()] == [f"m{i}" for i in range(5, 10)]
    assert scopes == ["personal"]  # was personal+project+chat per page
    scopes.clear()
    page = client.get("/api/memory", headers=headers, params={
        "q": "ranked", "limit": 5, "project_id": "proj1"})
    assert page.status_code == 200, page.text
    assert scopes == ["personal", "project"]


# --- 4. Analytics semantics pinned (extract-once refactor) ----------------

class _FakeStream:
    def __init__(self, rows):
        self.rows = rows

    def __aiter__(self):
        async def gen():
            for row in self.rows:
                yield row
        return gen()

    async def close(self):
        pass


class _FakeDb:
    def __init__(self, rows):
        self.rows = rows

    async def stream(self, _stmt):
        return _FakeStream(self.rows)


def test_analytics_chat_usage_exact_with_corrupt_rows():
    from backend.analytics.stats import get_chat_usage

    at = datetime(2026, 12, 1, tzinfo=UTC)
    rows = [
        (json.dumps({"model": "m1", "provider": "p1", "input_tokens": 10,
                     "output_tokens": 20, "estimated_cost_usd": 0.5,
                     "duration_ms": 100, "first_text_ms": 40}), at),
        ("not json{{", at),                      # corrupt: counted, no fields
        (json.dumps({"model": "m1", "provider": "p1",
                     "input_tokens": True,       # bool is not a number here
                     "output_tokens": 5, "duration_ms": "fast",
                     "first_text_ms": 999}), at),
        (json.dumps({"model": "m2", "provider": "p2", "input_tokens": 1,
                     "output_tokens": 2, "estimated_cost_usd": -1,
                     "duration_ms": 50, "first_text_ms": 80,  # > duration
                     "fallback": {"from_model": "m2", "to_model": "m1",
                                  "from_provider": "p2",
                                  "to_provider": "p1",
                                  "error_category": "timeout"}}), at),
        (json.dumps(["not", "a", "dict"]), at),
        (None, at),
    ]
    out = asyncio.run(get_chat_usage(_FakeDb(rows), "u1", at))
    summary = out["summary"]
    assert summary["messages"] == 6
    assert summary["input_tokens"] == 11 and summary["output_tokens"] == 22
    assert summary["token_samples"] == 2
    assert summary["cost_usd"] == 0.5 and summary["cost_samples"] == 1
    assert summary["average_duration_ms"] == 75
    # first_text counts when duration is absent/invalid (40 and 999);
    # 80 > its 50 duration does not.
    assert summary["average_first_text_ms"] == 520
    assert summary["first_text_samples"] == 2
    assert out["fallbacks"]["count"] == 1
    assert out["top_models"][0] == {"model": "m1", "count": 2}


# --- 5. Redaction regex hangs ---------------------------------------------

def test_redaction_long_runs_do_not_hang_and_still_redact():
    from backend.response_events import redact_secrets_and_pii

    for payload in ("a" * 50_000, "1" * 50_000, "12 " * 20_000,
                    "a." * 25_000):
        t0 = time.process_time()
        redact_secrets_and_pii(payload)
        assert time.process_time() - t0 < 0.5, payload[:10]
    out = redact_secrets_and_pii(
        "mail jane.doe@example.com or +1 415-555-0132, "
        "key sk-abcdefghijklmnop" + "qrstuvwxyz0123456789")
    assert "jane.doe@example.com" not in out
    assert "415-555-0132" not in out
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in out


def test_memory_defense_scan_long_run_does_not_hang():
    from backend.memory.defense import scan_text

    t0 = time.process_time()
    result = scan_text("a" * 50_000)
    assert time.process_time() - t0 < 0.5  # was ~3.1 s
    assert result["action"] == "allow"
    result = scan_text("contact jane.doe@example.com please")
    assert "jane.doe@example.com" not in result["redacted_text"]


# --- 6. Document edit zip bomb --------------------------------------------

def _bomb(fmt_part: str, size: int = 80_000_000) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(fmt_part, "A" * size)
    return buf.getvalue()


def test_document_edit_refuses_zip_bomb_honestly():
    from backend.skills.docgen import edit_document, generate_document

    with pytest.raises(ValueError, match="too large"):
        edit_document("docx", _bomb("word/document.xml"), "A", "B")
    with pytest.raises(ValueError, match="too large"):
        edit_document("xlsx", _bomb("xl/sharedStrings.xml"), "A", "B")
    # Normal documents still edit.
    data = generate_document(
        "docx", "Title", sections=[{"heading": "H", "body": "findme here"}])
    edited, count = edit_document("docx", data, "findme", "found")
    assert count >= 1 and edited != data
