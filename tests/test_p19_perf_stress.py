"""Phase 19 P19-PERF-STRESS: measured wins + stress/edge.

Profiled on base cf2ca44a (shared machine, CPU time quoted):
- summarize() hung on a valid 1.9M-char document with no sentence
  breaks (one giant "sentence"): each 200k chunk summarised to itself,
  so the chunk summaries re-combined to ~the same size and recursed
  without shrinking (>50 s, killed). A 190k one-sentence doc returned
  a 190k "summary".
- compare_documents section overlap was quadratic when sections share
  common words but each has a unique word (memo miss): 500 sections
  0.13 s, 1000 0.53 s, 2000 1.96 s, 4000 (258k chars) 7.67 s CPU —
  a 2M-char pair extrapolates to minutes, on the event loop.
- build_report rejected two valid 1.8M-char documents: the executive
  summary summarised the raw concatenation (3.6M > 2M cap).
- synthesize_across_files had no size cap at all (5M-char file
  accepted; the route's file_id path also skipped the cap), and a
  document with no sentence breaks produced a 637k-char "answer".
- extract_structured with 50 fields on 1.8M chars: 2.6 s CPU
  (splitlines + lowercasing every line repeated per field).
- All six document-capability routes ran CPU work on the event loop
  (compare pair at cap ~0.42 s CPU; report 20 docs ~0.7 s+).
- Avatar upload deleted the existing photo before writing the new
  one; gateway/design/extension/pack state overwrote in place
  (disk-full truncates the only copy — P18 leftover).
- segment_document bypassed document.py's PDF page / extracted-char
  / zip guards entirely.
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _doc(sentences: int) -> str:
    return "\n".join(
        f"Section {i} discusses topic {i % 50} with evidence {i * 7 % 997} "
        f"and conclusion number {i} for readers."
        for i in range(sentences))


# --- summarize: no hang, bounded summary -----------------------------------

def test_summarize_no_sentence_breaks_completes_bounded():
    from backend.document_capability import summarize

    for text in ("a" * 1_900_000, "word " * 380_000):
        start = time.process_time()
        result = summarize(text, "medium")
        elapsed = time.process_time() - start
        assert elapsed < 5.0, elapsed
        assert result["chunked"] is True
        assert result["source_chars"] == len(text)
        assert 0 < len(result["summary"]) <= 12_000, len(result["summary"])


def test_summarize_one_giant_sentence_is_bounded():
    from backend.document_capability import summarize

    result = summarize("word " * 38_000, "medium")  # 190k, one sentence
    assert 0 < len(result["summary"]) <= 12_000


# --- compare: many sections not quadratic ----------------------------------

def test_compare_many_unique_sections_bounded():
    from backend.document_capability import compare_documents

    many = "\n".join(
        f"# Head{i}\ncommon words here alpha{i} beta gamma delta epsilon."
        for i in range(4000))
    start = time.process_time()
    result = compare_documents(many, many)
    elapsed = time.process_time() - start
    assert elapsed < 2.0, elapsed
    assert result["similarity"] == 1.0
    assert result["section_overlap_method"] == "bounded"
    rows = {r["section"]: r for r in result["section_overlap"]}
    assert rows["Head7"]["best_match"] == "Head7"
    assert rows["Head7"]["overlap"] == 1.0
    assert result["section_overlap_count"] == 4000


def test_compare_small_section_overlap_stays_exact():
    from backend.document_capability import compare_documents

    result = compare_documents(
        "# Sales\nrevenue grew strongly this quarter.\n# Costs\ncosts fell.",
        "# Sales\nrevenue grew strongly this quarter.\n# Costs\ncosts rose.")
    assert result["section_overlap_method"] == "exact"
    rows = {r["section"]: r for r in result["section_overlap"]}
    assert rows["Sales"]["best_match"] == "Sales"
    assert rows["Sales"]["overlap"] == 1.0


# --- report / synthesize caps ----------------------------------------------

def test_report_two_large_valid_documents():
    from backend.document_capability import build_report

    text = _doc(14_000)  # ~1.27M chars each; combined > 2M cap
    assert len(text) > 1_000_000
    report = build_report("Big", [{"name": "A", "text": text},
                                   {"name": "B", "text": text}])
    assert report["executive_summary"]
    assert len(report["executive_summary"]) <= 12_000
    assert report["comparison"]["similarity"] == 1.0


def test_report_key_facts_bounded_with_counts():
    from backend.document_capability import build_report

    text = " ".join(f"person{i}@example.com" for i in range(500))
    report = build_report("Facts", [{"name": "A", "text": text + " Done."}])
    facts = report["sections"][0]["key_facts"]
    assert len(facts["emails"]) <= 100
    assert report["sections"][0]["key_fact_counts"]["emails"] == 500


def test_synthesize_oversize_file_refused_and_answer_bounded():
    from backend.document_capability import DocumentCapabilityError, synthesize_across_files

    with pytest.raises(DocumentCapabilityError):
        synthesize_across_files(
            [{"name": "A", "text": "topic evidence. " * 200_000}],  # 3.4M
            "topic evidence")
    many = "\n".join(
        f"# Head{i}\nTopic evidence sentence number {i} with detail{i}."
        for i in range(10_000))
    result = synthesize_across_files([{"name": "A", "text": many}],
                                     "topic evidence")
    assert 0 < len(result["answer"]) <= 12_000, len(result["answer"])
    assert result["citations"]


# --- extract: 50 fields not per-field rescans -------------------------------

def test_extract_fifty_fields_fast_and_correct():
    from backend.document_capability import extract_structured

    text = _doc(20_000)  # ~1.8M chars
    schema = {"fields": [{"name": f"field{i}", "type": "email"}
                         for i in range(50)]}
    start = time.process_time()
    result = extract_structured(text, schema)
    elapsed = time.process_time() - start
    assert elapsed < 1.2, elapsed
    assert result["total"] == 50 and result["found"] == 0
    hit = extract_structured(
        "Email: person@example.com\nTotal: $42.50",
        {"fields": [{"name": "email", "type": "email"},
                    {"name": "total", "type": "money"}]})
    assert hit["fields"] == {"email": "person@example.com", "total": "$42.50"}


# --- routes off the event loop ----------------------------------------------

def test_compare_route_does_not_block_event_loop(monkeypatch):
    from backend.api_routes import document_capability_routes as routes

    def slow_compare(*args):
        time.sleep(0.4)
        return {"similarity": 1.0}

    monkeypatch.setattr(routes, "compare_documents", slow_compare)

    async def run():
        lags = []

        async def heartbeat():
            last = time.perf_counter()
            for _ in range(60):
                await asyncio.sleep(0.01)
                now = time.perf_counter()
                lags.append(now - last)
                last = now

        task = asyncio.create_task(heartbeat())
        await asyncio.sleep(0.02)
        payload = routes.CompareIn(text_a="alpha", text_b="beta")
        result = await routes.compare_document_pair(
            payload, db=None, user=SimpleNamespace(id="u1"))
        await task
        return result, max(lags)

    result, max_lag = asyncio.run(run())
    assert result == {"similarity": 1.0}
    assert max_lag < 0.2, max_lag


# --- atomic overwrites (P18 leftover) ----------------------------------------

def test_avatar_write_failure_keeps_existing_photo(tmp_path, monkeypatch):
    from backend.api_routes import chat_perfection_routes as routes

    monkeypatch.setattr(routes.settings, "UPLOAD_DIR", tmp_path)
    avatar_dir = tmp_path / "avatars"
    avatar_dir.mkdir()
    old = avatar_dir / "u1.png"
    old.write_bytes(b"old-photo")

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    class FakeUpload:
        async def read(self, _n):
            return png

    async def fake_marker(db, user_id, value):
        return None

    monkeypatch.setattr(routes, "_set_avatar_marker", fake_marker)
    real_write_bytes = Path.write_bytes

    def failing_write_bytes(self, data):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_bytes", failing_write_bytes)
    try:
        result = asyncio.run(routes.upload_avatar(
            file=FakeUpload(), db=None,
            current_user=SimpleNamespace(id="u1")))
    finally:
        monkeypatch.setattr(Path, "write_bytes", real_write_bytes)
    # Either the new photo landed atomically or the old one survived;
    # never "old deleted and nothing there".
    assert result == {"profileAvatar": "photo"}
    assert old.is_file() and old.read_bytes() == png


def test_gateway_config_write_failure_keeps_old_config(tmp_path, monkeypatch):
    from backend import gateway_config

    config = tmp_path / "gateway.json"
    config.write_text('{"endpoint": "http://old.example/v1"}', encoding="utf-8")
    monkeypatch.setattr(gateway_config, "_CONFIG_PATH", config)
    monkeypatch.setattr(gateway_config, "_LEGACY_CONFIG_PATH",
                        tmp_path / "legacy.json")
    real_write_text = Path.write_text

    def failing_write_text(self, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_text", failing_write_text)
    try:
        endpoint = gateway_config.set_endpoint("http://new.example/v1")
    finally:
        monkeypatch.setattr(Path, "write_text", real_write_text)
    assert endpoint == "http://new.example/v1"
    assert "new.example" in config.read_text(encoding="utf-8")


# --- segment_document guards --------------------------------------------------

def test_segment_document_docx_over_cap_refused(tmp_path):
    from backend.document_capability import DocumentCapabilityError, segment_document
    from docx import Document as DocxDocument

    path = tmp_path / "huge.docx"
    doc = DocxDocument()
    doc.add_heading("Big", level=1)
    doc.add_paragraph("word " * 500_000)  # 2.5M chars > 2M cap
    doc.save(path)
    with pytest.raises(DocumentCapabilityError):
        segment_document(path, "docx")
