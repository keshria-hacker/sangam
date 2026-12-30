"""SG-0210/0212/0546/0552/0554/0555/0556/0558/0559/0560/0580: performance cluster.

Why: the 298-partials audit left these rows Partial on measured-proof
gaps (\"A production first-token latency target remains open\",
\"Motion and frame-time benchmarks remain open\", \"Production latency
budgets have yet to be established\", one generic \"Selected upload,
context and tool work is bounded\" decision shared by SG-0552/0555/
0556/0558/0559, \"Stream buffers and cleanup are exercised\" shared by
SG-0554/0560, \"End-to-end performance measurements remain open\").
The D-PERF decisions (RESUME.md, fifteenth batch) bound each row with
a stated, measured acceptance first; this file pins the deterministic
half of it. The browser half lives in ``tests/e2e/verify_workspace_tabs.py``
(``verify_perf_*``: frame pacing, render cost, long-run heap) and in
``tests/e2e/verify_app_smoke.py --perf-only`` (generation indicator +
TTFT in the real app with the mock provider).

Live-production latency on real hosted providers stays BLOCKED in the
SG-0210/SG-0546 decision text — the TTFT test below measures the real
``/api/chat/stream`` route with the deterministic provider fixture
(monkeypatched ``llm.stream_response_events``, the test_clarification.py
pattern), never a live provider.

Measured budgets (all local, isolated suite):
- TTFT (POST -> first streamed text byte): median <= 1000 ms, p95 <= 2000 ms
  over 10 runs; server ``first_text_ms`` agrees with the client-measured
  TTFT within 100 ms.
- Stage timings on a streamed reply: ``context_build_ms``,
  ``generation_first_text_ms``, ``generation_total_ms``,
  ``tool_execution_ms`` and (on the streamed event) ``persistence_ms``
  are present and >= 0; ``retrieval_ms`` is present only on turns that
  actually retrieve (file-less turns never retrieve).
- File profile: each representative file < 2000 ms wall, RSS delta < 100 MB.
- DB hot paths: the history message query is 1 statement, <= 500 ms for
  1000 messages, and EXPLAIN QUERY PLAN proves ix_messages_chat_history
  is used; the full history GET stays <= 8 statements (handler + auth),
  file listing <= 6.
- Concurrency: per-user/global caps enforced, 5th concurrent generation
  for one user -> 429 + Retry-After, slot released when the stream ends.
- Size limits: every row of ``RESOURCE_LIMITS`` names a real enforcement
  site; oversize chat payloads -> 422, oversize upload -> 413, over-cap
  TTS -> VoiceError, tool/skill outputs truncated at 8000 chars.
"""
from __future__ import annotations

import json
import os

try:
    import resource  # Unix-only (QA-02: absent on Windows)
except ImportError:  # pragma: no cover - Windows
    resource = None  # type: ignore[assignment]
import statistics
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from httpx import ASGITransport, AsyncClient

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

from backend import llm  # noqa: E402
from backend import ratelimit as _ratelimit
from backend.concurrency import (  # noqa: E402
    ConcurrencyLimiter,
    acquire_or_raise,
)
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.resource_limits import (  # noqa: E402
    MAX_CHAT_MAX_TOKENS,
    MAX_SKILL_OUTPUT_CHARS,
    MAX_TOOL_RESULT_CHARS,
    RESOURCE_LIMITS,
    truncate_text,
    truncate_tool_result,
)
from backend.response_events import ResponseEventBuilder  # noqa: E402
from backend.stage_timing import StageTimer  # noqa: E402

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"
PROMPT = "Explain context windows in one short paragraph."


# ---------------------------------------------------------------------------
# StageTimer (SG-0560)
# ---------------------------------------------------------------------------

def test_stage_timer_records_started_stage():
    timer = StageTimer()
    timer.start("context_build_ms")
    time.sleep(0.005)
    value = timer.stop("context_build_ms")
    assert value is not None and value >= 5.0, value
    assert timer.as_dict()["context_build_ms"] == value
    assert "context_build=5" in timer.log_line() or "context_build_ms=" in timer.log_line()


def test_stage_timer_stop_without_start_records_nothing():
    timer = StageTimer()
    assert timer.stop("never_started") is None
    assert timer.as_dict() == {}
    assert timer.log_line() == "no stages recorded"


def test_stage_timer_record_clamps_negatives_and_rounds():
    timer = StageTimer()
    assert timer.record("generation_total_ms", -3) == 0.0
    assert timer.record("tool_execution_ms", 12.3456) == 12.3
    assert timer.as_dict() == {"generation_total_ms": 0.0, "tool_execution_ms": 12.3}


def test_stage_timer_context_manager_times_block():
    timer = StageTimer()
    with timer.stage("retrieval_ms"):
        time.sleep(0.005)
    assert timer.as_dict()["retrieval_ms"] >= 5.0


# ---------------------------------------------------------------------------
# ConcurrencyLimiter (SG-0558)
# ---------------------------------------------------------------------------

def test_concurrency_per_user_cap():
    limiter = ConcurrencyLimiter(generation_per_user=2, generation_global=10)
    first = limiter.try_acquire("generation", "user-a")
    second = limiter.try_acquire("generation", "user-a")
    assert first is not None and second is not None
    assert limiter.try_acquire("generation", "user-a") is None
    # Another user is unaffected by user-a's cap.
    assert limiter.try_acquire("generation", "user-b") is not None
    limiter.release(first)
    assert limiter.try_acquire("generation", "user-a") is not None


def test_concurrency_global_cap_binds_before_per_user_cap():
    limiter = ConcurrencyLimiter(generation_per_user=10, generation_global=2)
    assert limiter.try_acquire("generation", "user-a") is not None
    assert limiter.try_acquire("generation", "user-b") is not None
    assert limiter.try_acquire("generation", "user-c") is None
    assert limiter.counts("generation")["global"] == 2


def test_concurrency_slots_are_independent_per_kind():
    limiter = ConcurrencyLimiter(generation_per_user=1, generation_global=1,
                                 upload_per_user=1, upload_global=1)
    assert limiter.try_acquire("generation", "user-a") is not None
    assert limiter.try_acquire("generation", "user-a") is None
    # The upload slot is a different budget entirely.
    assert limiter.try_acquire("upload", "user-a") is not None
    assert limiter.try_acquire("upload", "user-a") is None


def test_concurrency_release_is_safe_for_none_and_double_release():
    limiter = ConcurrencyLimiter(generation_per_user=1, generation_global=1)
    limiter.release(None)  # no-op, must not raise
    slot = limiter.try_acquire("generation", "user-a")
    limiter.release(slot)
    limiter.release(slot)  # double release: no-op, counts stay sane
    assert limiter.counts("generation") == {"global": 0, "per_user": {}}
    assert limiter.try_acquire("generation", "user-a") is not None


def test_concurrency_unknown_kind_fails_loudly():
    limiter = ConcurrencyLimiter()
    with pytest.raises(KeyError):
        limiter.try_acquire("teleport", "user-a")


def test_concurrency_acquire_or_raise_is_429_with_retry_after(monkeypatch):
    from backend import concurrency

    monkeypatch.setattr(
        concurrency, "limiter",
        ConcurrencyLimiter(generation_per_user=0, generation_global=0),
    )
    with pytest.raises(Exception) as excinfo:
        acquire_or_raise("generation", "user-a")
    assert excinfo.value.status_code == 429
    assert excinfo.value.headers["Retry-After"] == "5"
    assert "generation" in excinfo.value.detail


# ---------------------------------------------------------------------------
# Resource limits: parity + truncation (SG-0555 / SG-0556)
# ---------------------------------------------------------------------------

def test_resource_limits_table_names_a_real_enforcement_site():
    assert len(RESOURCE_LIMITS) >= 20
    for row in RESOURCE_LIMITS:
        assert row["name"] and row["value"] and row["enforced_at"] and row["behaviour"], row
    names = [row["name"] for row in RESOURCE_LIMITS]
    assert len(names) == len(set(names)), "duplicate limit names"


def test_resource_limits_match_settings_and_document_caps():
    from backend import document

    assert settings.MAX_UPLOAD_SIZE_MB == 25
    assert document.MAX_OCR_PAGES == 10
    assert document.MAX_OCR_FILE_SIZE_MB == 50
    assert settings.VOICE_MAX_TTS_CHARS == 2000
    assert settings.IMAGE_MAX_IMAGES == 2
    assert settings.WEB_SEARCH_MAX_RESULTS == 5


def test_resource_limits_match_chat_request_schema():
    from backend.schemas import ChatMessageIn, ChatStreamRequest

    def _constraint(field, attr):
        for item in field.metadata:
            if hasattr(item, attr):
                return getattr(item, attr)
        raise AssertionError(f"no {attr} constraint on {field}")

    fields = ChatStreamRequest.model_fields
    assert _constraint(fields["messages"], "max_length") == 200
    assert _constraint(fields["file_ids"], "max_length") == 10
    assert _constraint(fields["media_ids"], "max_length") == 10
    assert _constraint(fields["max_tokens"], "le") == 128_000
    assert _constraint(fields["resume_prefix"], "max_length") == 100_000
    assert _constraint(fields["audio_input"], "max_length") == 4 * ((2 * 1024 * 1024 + 2) // 3)
    assert _constraint(ChatMessageIn.model_fields["content"], "max_length") == 100_000


def test_resource_limits_match_skill_and_workflow_caps():
    from backend.hook_monitor import FIELD_CAP
    from backend.skills.bootstrap import BOOTSTRAP_OUTPUT_CAP

    assert BOOTSTRAP_OUTPUT_CAP == 4000
    assert FIELD_CAP == 2000
    workflows = (_MAINFILES / "mainfiles" / "backend" / "workflows.py").read_text(encoding="utf-8")
    assert "[:4000]" in workflows and "[:2000]" in workflows
    main_py = (_MAINFILES / "mainfiles" / "backend" / "main.py").read_text(encoding="utf-8")
    assert 'rotation="10 MB"' in main_py and 'retention="7 days"' in main_py


def test_truncate_tool_result_caps_at_8000_chars():
    big = {"payload": "x" * 20_000}
    result = truncate_tool_result(big)
    assert len(result) == MAX_TOOL_RESULT_CHARS
    assert result == json.dumps(big, default=str)[:8000]
    small = truncate_tool_result({"ok": True})
    assert small == json.dumps({"ok": True}, default=str)


def test_truncate_text_is_an_exact_slice():
    assert truncate_text("abcdef", 3) == "abc"
    assert truncate_text("ab", 10) == "ab"


def test_skill_output_cap_is_the_canonical_constant():
    skills_v2 = (_MAINFILES / "mainfiles" / "backend" / "api_routes" / "skills_v2_routes.py").read_text(encoding="utf-8")
    assert "MAX_SKILL_OUTPUT_CHARS" in skills_v2
    assert "result.stdout[:8000]" not in skills_v2 and "result.stderr[:8000]" not in skills_v2
    assert MAX_SKILL_OUTPUT_CHARS == 8000


def test_code_agent_tool_result_uses_the_canonical_truncator():
    code_agent = (_MAINFILES / "mainfiles" / "backend" / "code_agent.py").read_text(encoding="utf-8")
    assert "truncate_tool_result(result)" in code_agent
    assert "json.dumps(result, default=str)[:8000]" not in code_agent


def test_tts_over_cap_is_rejected_before_any_engine():
    from backend.voice.service import VoiceError, synthesize

    with pytest.raises(VoiceError, match="too long for TTS"):
        synthesize("x" * 2001)


def test_chat_request_oversize_payloads_are_422():
    from backend.schemas import ChatStreamRequest
    from pydantic import ValidationError

    base = {"model": "ollama::test-model",
            "messages": [{"role": "user", "content": "hi"}]}
    with pytest.raises(ValidationError):
        ChatStreamRequest(**{**base, "messages": [{"role": "user", "content": "hi"}] * 201})
    with pytest.raises(ValidationError):
        ChatStreamRequest(**{**base, "file_ids": ["a" * 12] * 11})
    with pytest.raises(ValidationError):
        ChatStreamRequest(**{**base, "max_tokens": MAX_CHAT_MAX_TOKENS + 1})
    with pytest.raises(ValidationError):
        ChatStreamRequest(**{**base, "resume_prefix": "x" * 100_001})
    with pytest.raises(ValidationError):
        ChatStreamRequest(**{**base, "messages": [{"role": "user", "content": "x" * 100_001}]})
    # At the caps, validation passes.
    ChatStreamRequest(**{**base, "messages": [{"role": "user", "content": "hi"}] * 200,
                         "max_tokens": MAX_CHAT_MAX_TOKENS})


# ---------------------------------------------------------------------------
# Memory recall skips the embedding on an empty collection (SG-0210)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_recall_skips_embedding_when_collection_empty(monkeypatch):
    """SG-0210 (D-PERF-1): with no memories stored, recall returns []
    without ever calling the embedding-backed query. The flag (not the
    return value) is the assertion: recall swallows query errors and
    returns [] anyway, so only 'query was never called' proves the skip."""
    from backend.memory import retrieval

    calls: list[dict] = []

    class EmptyCollection:
        def count(self):
            return 0

        def query(self, **kwargs):
            calls.append(kwargs)
            return {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}

    monkeypatch.setattr(retrieval, "_get_collection", EmptyCollection)
    assert await retrieval.recall("anything at all") == []
    assert calls == []


@pytest.mark.asyncio
async def test_recall_still_queries_when_collection_nonempty(monkeypatch):
    """The skip is only for the provably-empty case: a non-empty
    collection still runs the query (here returning no hits)."""
    from backend.memory import retrieval

    calls: list[dict] = []

    class OneRowCollection:
        def count(self):
            return 1

        def query(self, **kwargs):
            calls.append(kwargs)
            return {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}

    monkeypatch.setattr(retrieval, "_get_collection", OneRowCollection)
    assert await retrieval.recall("anything at all") == []
    assert len(calls) == 1


# ---------------------------------------------------------------------------
# File processing profile (SG-0552)
# ---------------------------------------------------------------------------

def _rss_kib() -> int:
    if resource is not None:
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Windows (QA-02): peak working set via psapi, KiB like ru_maxrss on
    # Linux. Best-effort: 0 keeps the delta assert vacuous rather than
    # failing collection/profile on a platform without getrusage.
    try:  # pragma: no cover - Windows only
        import ctypes
        from ctypes import wintypes

        class _Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD),
                        ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]

        counters = _Counters()
        counters.cb = ctypes.sizeof(counters)
        handle = ctypes.windll.kernel32.GetCurrentProcess()  # type: ignore[attr-defined]
        if ctypes.windll.psapi.GetProcessMemoryInfo(  # type: ignore[attr-defined]
                handle, ctypes.byref(counters), counters.cb):
            return int(counters.PeakWorkingSetSize) // 1024
    except Exception:  # noqa: BLE001 - RSS is a budget signal, not a gate
        pass
    return 0


def _profile_extract(path: Path, extension: str) -> tuple[float, int]:
    from backend.document import extract_text

    rss_before = _rss_kib()
    started = time.perf_counter()
    text = extract_text(path, extension)
    elapsed_ms = (time.perf_counter() - started) * 1000
    rss_delta_kib = max(0, _rss_kib() - rss_before)
    assert text, f"no text extracted from {path.name}"
    return elapsed_ms, rss_delta_kib


def test_file_processing_profile(tmp_path):
    """Representative files: wall time < 2000 ms, RSS delta < 100 MB each."""
    from docx import Document as DocxDocument
    from openpyxl import Workbook
    from pptx import Presentation

    fixtures: list[tuple[Path, str, str]] = []
    for size_kib, label in ((1, "1KB"), (100, "100KB"), (1024, "1MB")):
        path = tmp_path / f"notes-{label}.txt"
        path.write_text("Performance fixture line.\n" * (size_kib * 1024 // 26), encoding="utf-8")
        fixtures.append((path, "txt", f"txt-{label}"))
    csv_path = tmp_path / "data-200rows.csv"
    csv_path.write_text("a,b,c,d,e\n" + "".join(f"{i},v{i},1.5,yes,note-{i}\n" for i in range(200)), encoding="utf-8")
    fixtures.append((csv_path, "csv", "csv-200rows"))
    xlsx_path = tmp_path / "data-200rows.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    for row in range(1, 201):
        sheet.append([row, f"value-{row}", 1.5, "yes", f"note-{row}"])
    workbook.save(xlsx_path)
    fixtures.append((xlsx_path, "xlsx", "xlsx-200rows"))
    docx_path = tmp_path / "report.docx"
    doc = DocxDocument()
    for i in range(50):
        doc.add_paragraph(f"Report paragraph {i}: the quick brown fox jumps over the lazy dog.")
    doc.save(docx_path)
    fixtures.append((docx_path, "docx", "docx-50paras"))
    pptx_path = tmp_path / "deck.pptx"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "Performance deck"
    slide.placeholders[1].text = "Bullet one\nBullet two\nBullet three"
    presentation.save(pptx_path)
    fixtures.append((pptx_path, "pptx", "pptx-1slide"))

    measured: list[tuple[str, float, float]] = []
    # OPT-3: document extractors import their format libs lazily, so the
    # first extract of each format pays a one-time import (~0.75 s for
    # pandas on CSV). Warm each extractor once, untimed — this test
    # measures steady-state extract speed; the one-time import cost is
    # covered by test_opt3_startup_hot_paths.py and the live probes,
    # not by this per-file budget.
    for path, extension, _label in fixtures:
        _profile_extract(path, extension)
    for path, extension, label in fixtures:
        elapsed_ms, rss_delta_kib = _profile_extract(path, extension)
        rss_delta_mb = rss_delta_kib / 1024
        measured.append((label, elapsed_ms, rss_delta_mb))
        assert elapsed_ms < 2000, (label, elapsed_ms)
        assert rss_delta_mb < 100, (label, rss_delta_mb)
    print("\nFile profile (label, wall ms, RSS delta MB): "
          + "; ".join(f"{label} {ms:.1f}ms +{mb:.1f}MB" for label, ms, mb in measured))


# ---------------------------------------------------------------------------
# Async client harness (TTFT / stage timings / concurrency / DB profile)
# ---------------------------------------------------------------------------

def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.fixture
async def client(tmp_path):
    _bind_test_engine(tmp_path)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await engine.dispose()


@pytest.fixture
async def auth_client(client):
    resp = await client.post("/api/auth/register", json={"username": "tester", "password": "Password123"})
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


def _stream_fixture(**request):
    async def _generate():
        builder = ResponseEventBuilder("ollama", request["model_id"], request.get("message_id"))
        yield builder.message_start()
        for event in builder.text_delta("Saved fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()
    return _generate()


def _parse_sse_events(raw: bytes) -> list[tuple[str, str]]:
    events: list[tuple[str, str]] = []
    for block in raw.decode("utf-8", errors="replace").split("\n\n"):
        event = data = None
        for line in block.splitlines():
            if line.startswith("event:"):
                event = line[len("event:"):].strip()
            elif line.startswith("data:"):
                data = line[len("data:"):].strip()
        if event and data is not None:
            events.append((event, data))
    return events


@pytest.mark.asyncio
async def test_ttft_and_stage_timings_on_real_stream_route(auth_client, monkeypatch):
    """SG-0210/SG-0546 (D-PERF-1) + SG-0560 (D-PERF-10): TTFT measured on
    the real /api/chat/stream route with the deterministic provider
    fixture; stage timings ride on the streamed generation_details event."""
    monkeypatch.setattr(llm, "stream_response_events",
                        _stream_fixture)
    ttfts: list[float] = []
    for _ in range(10):
        started = time.perf_counter()
        first_text_at: float | None = None
        raw = b""
        async with auth_client.stream("POST", "/api/chat/stream", json={
            "model": "ollama::test-model",
            "messages": [{"role": "user", "content": PROMPT}],
        }) as response:
            assert response.status_code == 200, response.text
            async for chunk in response.aiter_bytes():
                raw += chunk
                if first_text_at is None and b"text_delta" in chunk:
                    first_text_at = time.perf_counter()
        assert first_text_at is not None, "no text_delta arrived"
        ttfts.append((first_text_at - started) * 1000)
    median = statistics.median(ttfts)
    p95 = sorted(ttfts)[int(0.95 * len(ttfts)) - 1]
    print(f"\nTTFT over 10 runs (ms): {[round(v, 1) for v in ttfts]} "
          f"median={median:.1f} p95={p95:.1f}")
    assert median <= 1000, ttfts
    assert p95 <= 2000, ttfts

    events = _parse_sse_events(raw)
    details = [json.loads(data) for event, data in events if event == "generation_details"]
    assert details, events
    generation = details[-1]
    # Server-side first_text_ms must agree with the client-measured TTFT.
    assert generation["first_text_ms"] is not None
    assert abs(generation["first_text_ms"] - ttfts[-1]) <= 100, (generation, ttfts[-1])
    stages = generation["stage_timings_ms"]
    for key in ("context_build_ms", "memory_recall_ms", "generation_first_text_ms",
                "generation_total_ms", "tool_execution_ms", "persistence_ms"):
        assert key in stages and stages[key] >= 0, stages
    # No retrieval ran on this file-less turn: the stage is absent, not 0.
    assert "retrieval_ms" not in stages, stages
    assert stages["generation_first_text_ms"] == generation["first_text_ms"]


@pytest.mark.asyncio
async def test_generation_concurrency_429_and_release(auth_client, monkeypatch):
    """SG-0558 (D-PERF-7): 3rd concurrent generation for one user -> 429
    with Retry-After; the slot is released when the stream ends."""
    from backend import concurrency

    monkeypatch.setattr(
        concurrency, "limiter",
        ConcurrencyLimiter(generation_per_user=2, generation_global=4),
    )

    async def slow_stream(**request):
        import asyncio

        builder = ResponseEventBuilder("ollama", request["model_id"], request.get("message_id"))
        yield builder.message_start()
        for _ in range(4):
            await asyncio.sleep(0.3)
            for event in builder.text_delta("slow "):
                yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", slow_stream)

    async def run_stream():
        async with auth_client.stream("POST", "/api/chat/stream", json={
            "model": "ollama::test-model",
            "messages": [{"role": "user", "content": PROMPT}],
        }) as response:
            assert response.status_code == 200, response.text
            await response.aread()

    import asyncio

    first = asyncio.create_task(run_stream())
    second = asyncio.create_task(run_stream())
    # Wait until both streams hold their slots (their chats exist).
    chats_before_reject: list = []
    for _ in range(20):
        await asyncio.sleep(0.1)
        chats_before_reject = (await auth_client.get("/api/chats")).json()
        if len(chats_before_reject) == 2:
            break
    assert len(chats_before_reject) == 2, chats_before_reject
    rejected = await auth_client.post("/api/chat/stream", json={
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": PROMPT}],
    })
    assert rejected.status_code == 429, rejected.text
    assert rejected.headers.get("Retry-After") == "5"
    # The rejected request must not leave the empty chat it created behind.
    chats_after_reject = (await auth_client.get("/api/chats")).json()
    assert len(chats_after_reject) == len(chats_before_reject), chats_after_reject
    await first
    await second
    # Slots released: a fresh generation succeeds.
    async with auth_client.stream("POST", "/api/chat/stream", json={
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": PROMPT}],
    }) as response:
        assert response.status_code == 200, response.text
        await response.aread()


@pytest.mark.asyncio
async def test_upload_oversize_is_413(auth_client, monkeypatch):
    """SG-0556 (D-PERF-6): the 25 MB upload cap rejects before reading
    into memory. The cap itself is shrunk to 0 MB here so the 413 path
    is exercised without sending 25 MB; the value 25 is pinned by the
    parity test above."""
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 0)
    resp = await auth_client.post(
        "/api/files", files={"file": ("tiny.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 413, resp.text


@pytest.mark.asyncio
async def test_upload_concurrency_429(auth_client, monkeypatch):
    """SG-0558 (D-PERF-7): with no upload slot free, upload -> 429."""
    from backend import concurrency

    monkeypatch.setattr(
        concurrency, "limiter",
        ConcurrencyLimiter(upload_per_user=0, upload_global=0),
    )
    resp = await auth_client.post(
        "/api/files", files={"file": ("tiny.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 429, resp.text
    assert resp.headers.get("Retry-After") == "5"


@pytest.mark.asyncio
async def test_db_hot_paths_query_profile(auth_client, tmp_path):
    """SG-0559 (D-PERF-8): statement counts + timings on the hot paths,
    and EXPLAIN QUERY PLAN proof that the history query uses its index."""
    import secrets

    from backend.auth import _hash_password
    from backend.models import Chat, Message, User
    from sqlalchemy import event, select, text

    engine = get_engine()
    counts = {"n": 0}
    statements: list[str] = []

    def _count(conn, cursor, statement, parameters, context, executemany):  # noqa: PLR0917 — SQLAlchemy before_cursor_execute listener signature is fixed by the framework; all six positional args required
        counts["n"] += 1
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", _count)
    try:
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="profile-reader", password_salt=salt,
                        password_hash=_hash_password("ReaderPassword123", salt)))
            chat = Chat(title="Profile chat", model="ollama::test-model")
            db.add(chat)
            await db.flush()
            for i in range(1000):
                db.add(Message(chat_id=chat.id, role="user" if i % 2 == 0 else "assistant",
                               content=f"Message {i} " + "body text. " * 5))
            await db.commit()
            chat_id = chat.id

        # (a) The exact history query shape the route streams: 1 statement.
        counts["n"] = 0
        statements.clear()
        started = time.perf_counter()
        async with AsyncSessionLocal() as db:
            result = await db.stream_scalars(
                select(Message).where(Message.chat_id == chat_id)
                .order_by(Message.created_at).execution_options(yield_per=200)
            )
            rows = [row async for row in result]
        elapsed_ms = (time.perf_counter() - started) * 1000
        assert len(rows) == 1000
        print(f"\nHistory query: {counts['n']} statement(s), {elapsed_ms:.1f} ms for 1000 messages")
        assert counts["n"] == 1, statements
        assert elapsed_ms <= 500, elapsed_ms

        # (b) EXPLAIN QUERY PLAN proves the index is used.
        async with AsyncSessionLocal() as db:
            plan = (await db.execute(text(
                "EXPLAIN QUERY PLAN SELECT * FROM messages "
                "WHERE chat_id = :chat_id ORDER BY created_at"
            ), {"chat_id": chat_id})).all()
        plan_text = " ".join(str(row) for row in plan)
        assert "ix_messages_chat_history" in plan_text, plan_text

        # (c) History GET over HTTP (handler + auth): bounded page + fast,
        # and the whole history still reachable by paging.
        # Stabilisation batch 5 (D-STAB5-2): the default page is the latest
        # 200, not the whole history — a 1,000-message chat no longer
        # serialises 1,000 rows into one response. This assertion used to
        # pin the unbounded read (len == 1000); the new contract pins the
        # page (len == 200, has_more, total count) plus a full paged walk.
        # One warm-up GET first: the first call to this route costs
        # ~1,030 ms even on the stashed baseline (first-call warm-up,
        # measured 1,081 ms baseline vs 1,027 ms with paging; steady state
        # 60 ms baseline vs 21–26 ms paged), so timing the first call
        # measures warm-up, not the handler. The bound below is the
        # steady-state handler cost.
        warmup = await auth_client.get(f"/api/chats/{chat_id}")
        assert warmup.status_code == 200, warmup.text
        counts["n"] = 0
        started = time.perf_counter()
        resp = await auth_client.get(f"/api/chats/{chat_id}")
        elapsed_ms = (time.perf_counter() - started) * 1000
        assert resp.status_code == 200, resp.text
        page = resp.json()
        assert len(page["messages"]) == 200
        assert page["has_more"] is True
        assert page["message_count"] == 1000
        print(f"History GET: {counts['n']} statements, {elapsed_ms:.1f} ms")
        assert counts["n"] <= 8, statements
        assert elapsed_ms <= 1000, elapsed_ms
        seen = [m["id"] for m in page["messages"]]
        walk_started = time.perf_counter()
        while page["has_more"]:
            page = (await auth_client.get(
                f"/api/chats/{chat_id}", params={"before": page["messages"][0]["id"]})).json()
            seen = [m["id"] for m in page["messages"]] + seen
        walk_ms = (time.perf_counter() - walk_started) * 1000
        assert len(seen) == 1000 and len(set(seen)) == 1000
        print(f"History walk: {walk_ms:.1f} ms for 1000 messages in pages")
        assert walk_ms <= 2000, walk_ms

        # (d) File listing over HTTP: bounded statement count.
        counts["n"] = 0
        resp = await auth_client.get("/api/files")
        assert resp.status_code == 200, resp.text
        print(f"File listing GET: {counts['n']} statements")
        assert counts["n"] <= 6, statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _count)
