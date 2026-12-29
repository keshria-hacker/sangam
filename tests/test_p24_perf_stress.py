"""P24-PERF-STRESS: user-regex hangs, zip sniff bomb, quadratic sorts.

Failing-first findings (measured on base 362c93cc):
- declarative inlet filters: ``(a|aa)+$`` / ``(\\w+\\s?)*$`` pass the
  crude catastrophic check and hang exponentially on every message;
  an invalid replacement (``\\9``) validates, then crashes apply.
- code-graph find_all: unbounded user regex over every symbol
  (5 symbols, 20-char names: 1.26 s CPU; 24 chars: >29 s) and
  unbounded result lists.
- RAG separator chunking: same exponential split (32 chars: 1.31 s).
- spreadsheet ``_is_ods`` inflated the whole ``mimetype`` member
  before the zip-bomb guard (49 KB file -> 50 MB member, 131 MB peak).
- reflection consolidation: pairwise SequenceMatcher, 400 records
  17.3 s CPU.
- auto-routing sort keys called ``rows.index(row)`` per row
  (5,000 rows: 0.45 s CPU) though ``sorted`` is already stable.
"""
from __future__ import annotations

import io
import time
import tracemalloc
import zipfile

import pytest


def test_inlet_filter_catastrophic_pattern_is_bounded():
    from backend.declarative_ext import DeclarativeExtError, apply_filters, validate_filters

    filters = validate_filters([{
        "label": "x", "pattern": r"(a|aa)+$", "kind": "regex",
        "replacement": "[r]"}])
    start = time.monotonic()
    with pytest.raises(DeclarativeExtError):
        apply_filters("a" * 40 + "!", filters)
    assert time.monotonic() - start < 10


def test_inlet_filter_invalid_replacement_rejected_at_save():
    from backend.declarative_ext import DeclarativeExtError, validate_filters

    with pytest.raises(DeclarativeExtError):
        validate_filters([{
            "label": "y", "pattern": r"(a)", "kind": "regex",
            "replacement": r"\9"}])
    # A valid group reference still saves and applies.
    from backend.declarative_ext import apply_filters

    ok = validate_filters([{
        "label": "y", "pattern": r"(a+)", "kind": "regex",
        "replacement": r"[\1]"}])
    assert apply_filters("aa b a", ok) == ("[aa] b [a]", ["y"])


def test_inlet_filter_zero_width_expansion_is_bounded():
    from backend.declarative_ext import DeclarativeExtError, apply_filters

    filters = [{"label": "x", "pattern": r"(?=a)", "kind": "regex",
                "replacement": "x" * 100, "enabled": True}]
    with pytest.raises(DeclarativeExtError):
        apply_filters("a" * 20_000, filters)


def test_code_graph_find_all_catastrophic_pattern_is_bounded():
    from backend.code_graph_queries import find_all

    graph = {"symbols": {
        f"s{i}": {"name": "a" * 30, "qualname": "q",
                  "signature": "a" * 30 + "!", "kind": "function", "file": "f.py", "line": 1}
        for i in range(5)}}
    start = time.monotonic()
    result = find_all(graph, r"(a|aa)+$")
    assert time.monotonic() - start < 10
    assert result["error"]


def test_code_graph_find_all_caps_results_and_pattern():
    from backend.code_graph_queries import find_all

    graph = {"symbols": {
        f"s{i}": {"name": "alpha", "qualname": "q",
                  "signature": "def alpha()", "kind": "function", "file": "f.py", "line": 1}
        for i in range(2_000)}}
    result = find_all(graph, "alpha")
    assert len(result["results"]) <= 500
    assert result["truncated"] is True
    assert find_all(graph, "a" * 5_000)["error"]


def test_rag_separator_catastrophic_pattern_falls_back():
    from backend.rag import _chunk_units

    start = time.monotonic()
    units = _chunk_units("a" * 40 + "!", "separator", r"(a|aa)+$")
    assert time.monotonic() - start < 10
    assert units is None  # paragraph fallback, the bad-regex contract


def test_rag_separator_normal_split_unchanged():
    from backend.rag import _chunk_units

    assert _chunk_units("one---two---three", "separator", r"-+") == [
        "one", "two", "three"]


def test_is_ods_does_not_inflate_mimetype_bomb():
    from backend.spreadsheet import _is_ods

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", b"A" * 50_000_000)
        zf.writestr("content.xml", "<x/>")
    data = buf.getvalue()
    assert len(data) < 200_000
    tracemalloc.start()
    try:
        assert _is_ods(data) is False
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 5_000_000


def test_is_ods_still_detects_real_ods():
    from backend.spreadsheet import _is_ods

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        zf.writestr("content.xml", "<x/>")
    assert _is_ods(buf.getvalue()) is True


def test_reflection_consolidation_scales_and_stays_exact():
    import random
    import string

    from backend.reflection import plan_consolidation, triage_new

    rng = random.Random(1)
    words = ["".join(rng.choices(string.ascii_lowercase, k=6))
             for _ in range(500)]
    records = [{"id": str(i),
                "content": " ".join(rng.choices(words, k=30)),
                "created_at": "2026-01-01"} for i in range(400)]
    # A near-duplicate of record 0 must still merge.
    records.append({"id": "dup", "content": records[0]["content"] + " x",
                    "created_at": "2026-01-02"})
    start = time.process_time()
    plan = plan_consolidation(records)
    assert time.process_time() - start < 10
    assert "dup" in plan["delete"]
    assert triage_new(records[0]["content"], records) == "restates"
    assert triage_new("completely unrelated words about cooking rice",
                      records) in ("new", "changes")


def test_auto_routing_order_unchanged_and_not_quadratic():
    from backend.auto_routing import order_combo_steps

    rows = [{"model": f"m{i}", "quota_remaining": float(i % 5)}
            for i in range(5_000)]
    # Only the calling thread performs the sort. Other tests can leave
    # worker threads running in the same process.
    start = time.thread_time()
    ordered = order_combo_steps(rows, "headroom")
    assert time.thread_time() - start < 0.2
    # Highest quota first, written order within a tier (stable sort).
    assert [r["model"] for r in ordered[:3]] == ["m4", "m9", "m14"]
    assert ordered[-1]["quota_remaining"] == 0.0
