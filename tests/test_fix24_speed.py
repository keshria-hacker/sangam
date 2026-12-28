"""FIX24 hunt — speed / performance / memory (fix round 24).

Measured seeded on the throttled VM (medians; parallel workers, so
timings relative — counts exact): tokenize re-sorted 507 acronym
expansions and re-ran _prepare three times per call (query
0.61 -> 0.11 ms, sentence 2.38 -> 0.49 ms); best_quote rebuilt the
query side of coverage for every sentence (50 sentences
226 -> 9.3 ms); hybrid_rank tokenized the keyword pool twice and
built citations for every fused candidate before slicing top_k
(100 candidates top-5 9.79 -> 4.02 s under load); graph-canvas
subgraph rewrite backtracked quadratically on unclosed
placeholders (16 KB 389 -> 0.05 ms); json_store kept one lock per
store path forever (20,000 seeded -> 0 retained); static serving
resolved the frontend root and stat'ed twice per asset
(0.168 -> 0.136 ms). First load unchanged 451,573 B gz (budget
455,000). No composer/chat-path or CSS/JS change; owner
speed/mobile protected.
"""
from __future__ import annotations

import gc
import gzip
import os
import random
import re
import sys
import threading
import time
from pathlib import Path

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
<<<<<<< HEAD
    assert source_gz == 421_455, source_gz  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert source_gz == 420_096, source_gz  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    assert source_gz <= 455_000             # budget unchanged


def test_tokenize_and_coverage_semantics_pinned():
    from backend.hybrid_retrieval import (
        best_quote,
        query_term_coverage,
        tokenize,
    )

    # Acronym expansion both directions, longest-phrase-first.
    assert "gst" in tokenize("goods and services tax filing")
    assert "goods" in tokenize("GST filing")
    assert tokenize("purple widgets revenue") == [
        "purple", "widgets", "widget", "revenue"]
    assert query_term_coverage("purple widgets", "teal widgets") == 0.5
    assert query_term_coverage("the and of", "anything") == 1.0
    assert query_term_coverage("purple widgets", "") == 0.0
    text = ("Teal widgets grew. Purple widgets revenue rose. "
            "Purple widgets revenue again.")
    # First full-coverage sentence wins ties (early exit keeps it).
    assert best_quote("purple widgets revenue", text) == \
        "Purple widgets revenue rose."
    assert best_quote("", text) == "Teal widgets grew."
    assert best_quote("purple", "") == ""


def test_hybrid_rank_citations_only_for_returned_rows():
    from backend.hybrid_retrieval import hybrid_rank, rerank

    cands = [{"id": str(i),
              "text": f"purple widgets revenue {i}. other text.",
              "vector_score": 0.1 * i} for i in range(20)]
    out = hybrid_rank("purple widgets", [dict(c) for c in cands],
                      [dict(c) for c in cands], top_k=5)
    assert len(out) == 5
    assert all("citation" in row for row in out)
    # Direct rerank (no limit) still cites every row.
    full = rerank("purple widgets", [dict(c) for c in cands])
    assert len(full) == 20
    assert all("citation" in row for row in full)
    # Scores/order identical between the two shapes for the top rows.
    assert [r["id"] for r in out] == [r["id"] for r in full[:5]]
    assert [r["score"] for r in out] == [r["score"] for r in full[:5]]
    # Stopwords-only query still ranks (zero keyword scores).
    assert hybrid_rank("the and", [dict(c) for c in cands],
                       [dict(c) for c in cands], top_k=3)


def test_graph_rewrite_matches_old_regex_and_is_linear():
    from backend.graph_canvas import _rewrite

    def old_rewrite(value, prefix, params):
        def sub(match):
            inner = match.group(0)
            key = inner[2:].strip()
            if key.startswith("input."):
                name = key[6:].split(".")[0].strip()
                if name in params:
                    return str(params[name])
            return re.sub(r"nodes\.([A-Za-z0-9_-]+)",
                          lambda m: f"nodes.{prefix}__{m.group(1)}",
                          inner)
        return re.sub(r"\{\{[^}]*\}\}", sub, value)

    rng = random.Random(24)
    alphabet = "{}ab.inputnodesx "
    for _ in range(3000):
        s = "".join(rng.choice(alphabet)
                    for _ in range(rng.randrange(0, 60)))
        assert _rewrite(s, "p", {"x": "Y"}) == \
            old_rewrite(s, "p", {"x": "Y"}), repr(s)
    for s in ("{{input.name}}", "{{nodes.a}} {{input.x}}",
              "{{{nodes.a}}}", "{{a} {{nodes.b}}", "{{a}}}}",
              "a{{nodes.x.y}}b"):
        assert _rewrite(s, "p", {"x": "Y"}) == old_rewrite(s, "p", {"x": "Y"})
    start = time.perf_counter()
    assert _rewrite("{{" * 8000, "p", {}) == "{{" * 8000
    assert time.perf_counter() - start < 1.0  # was ~390 ms+ quadratic


def test_json_store_locks_not_retained(tmp_path):
    from backend import json_store

    held = json_store._lock_for(tmp_path / "a.json")
    # While held, concurrent callers share the one lock object.
    assert json_store._lock_for(tmp_path / "a.json") is held
    for i in range(2000):
        json_store._lock_for(tmp_path / f"store-{i}.json")
    gc.collect()
    # Only the still-held lock remains registered.
    assert len(json_store._path_locks) == 1
    # Mutual exclusion still works through the shared lock.
    order = []

    def writer(tag):
        with json_store._lock_for(tmp_path / "a.json"):
            order.append(tag)

    threads = [threading.Thread(target=writer, args=(i,))
               for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(order) == [0, 1, 2, 3]
    del held
    gc.collect()
    assert len(json_store._path_locks) == 0


def test_static_response_semantics_pinned():
    from backend.frontend_static import static_file_response

    resp = static_file_response("js/app.js", accept_encoding="gzip")
    assert resp is not None and resp.status_code == 200
    etag = resp.headers["etag"]
    again = static_file_response(
        "js/app.js", accept_encoding="gzip", if_none_match=etag)
    assert again is not None and again.status_code == 304
    weak = static_file_response(
        "js/app.js", accept_encoding="gzip",
        if_none_match=f'W/{etag}, "other"')
    assert weak is not None and weak.status_code == 304
    assert static_file_response("missing.png") is None
    assert static_file_response("../backend/config.py") is None
    spa = static_file_response("some/route")
    assert spa is not None and spa.status_code == 200
    assert static_file_response("a\x00b") is None
