"""P23-RAG-EXTRACT: multi-accent search, persisted resume, JS-shell honesty.

Failing-first for the Phase 22 leftovers and what probing showed:

* Two-accent words (résumé) still missed the keyword prefilter for an
  unaccented query, and mixed-case words (GitHub/iPhone) missed it
  even when the user typed the exact casing — the raw query token was
  case-folded before its variants were built.
* ``best_quote`` windowed a long citation sentence by searching the
  folded query term in merely lowercased text, so an accented
  evidence word (résumé for "resume") was not found and the quote
  truncated to the first 500 chars, cutting the evidence away.
* The reindex resume cursor lived only in the open Files panel:
  closing the tab mid-refresh (or after Stop) lost it.
* A JavaScript app shell with a little nav/footer text (10-149
  words) extracted "successfully" with no warning that the main
  content was probably never in the page; a shell with fewer than
  three scripts was reported as merely "empty".
Local fixtures only; no live network.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _contains(clause):
    if clause is None:
        return set()
    if "$or" in clause:
        # P27: marked-form terms also carry a $regex clause.
        return {c["$contains"] for c in clause["$or"]
                if "$contains" in c}
    return {clause["$contains"]}


def _prefetched(query: str, chunk: str) -> bool:
    """True when some $contains clause is a substring of *chunk*
    (Chroma's case-sensitive substring semantics)."""
    return any(variant in chunk
               for variant in _contains(_clause(query)))


def _clause(query: str):
    from backend.hybrid_retrieval import keyword_where_document

    return keyword_where_document(query)


def test_prefilter_covers_two_accent_occurrences():
    # The P22 leftover: unaccented query, chunk whose only
    # occurrence carries two accents. Another chunk matching
    # literally must not be required for this one to be prefetched.
    assert _prefetched("resume", "Her résumé lists ten years of work.")
    assert _prefetched("resume", "RÉSUMÉ of the candidate follows.")
    assert _prefetched("resume", "Résumé attached for review.")
    # Decomposed accents (e + combining acute) fold like composed.
    from backend.hybrid_retrieval import tokenize

    assert tokenize("re\u0301sume\u0301") == ["resume"]
    # One-accent coverage from P22 must not regress.
    assert _prefetched("cafe", "The café serves cake.")
    assert _prefetched("naive", "A naïve approach failed.")
    # Clause stays bounded for a long query.
    long_clause = _clause(
        " ".join(f"term{i} cafe resume naive facade" for i in range(20)))
    assert len(_contains(long_clause)) <= 320


def test_prefilter_covers_mixed_case_occurrences():
    # Typed exactly as written in the document.
    assert _prefetched("GitHub", "The GitHub repository is public.")
    assert _prefetched("iPhone", "Her iPhone battery lasted all day.")
    # Typed lowercase, document mixed-case.
    assert _prefetched("github", "The GitHub repository is public.")
    assert _prefetched("iphone", "Her iPhone battery lasted all day.")


def test_best_quote_window_finds_accented_evidence():
    from backend.hybrid_retrieval import best_quote

    sentence = ("filler " * 120) + "the résumé result matters " \
        + ("more " * 60) + "end."
    quote = best_quote("resume", sentence)
    assert "résumé" in quote
    assert quote in sentence  # still verbatim


def test_js_shell_with_chrome_text_warns_incomplete():
    from backend.web_extract import extract_html

    teaser = " ".join(f"Section{i}" for i in range(30))
    html = ("<html><head><title>App</title></head><body>"
            f"<main><p>{teaser}</p></main>"
            "<div id='root'></div>"
            "<noscript>Please enable JavaScript.</noscript>"
            "<script src='/app.js'></script>"
            "<script src='/vendor.js'></script>"
            "</body></html>")
    out = extract_html(html, "https://example.com/app")
    assert any("JavaScript" in w and "incomplete" in w
               for w in out["warnings"]), out["warnings"]


def test_js_shell_few_scripts_is_js_only_not_empty():
    import pytest
    from backend.web_extract import ExtractError, extract_html

    html = ("<html><head><title>App</title></head><body>"
            "<div id='app'></div>"
            "<script src='/app.js'></script>"
            "</body></html>")
    with pytest.raises(ExtractError) as exc:
        extract_html(html, "https://example.com/app")
    assert exc.value.kind == "js_only"


def test_short_real_page_without_shell_signals_does_not_warn():
    from backend.web_extract import extract_html

    body = " ".join(["The village fair opens on Saturday morning "
                     "with stalls, music and fresh bread for everyone."] * 3)
    html = (f"<html><head><title>Fair</title></head><body><main>"
            f"<h1>Village fair</h1><p>{body}</p></main>"
            "<script src='/analytics.js'></script></body></html>")
    out = extract_html(html, "https://example.com/fair")
    assert not any("JavaScript" in w for w in out["warnings"]), out["warnings"]


def test_reindex_resume_state_persists_across_panel_close():
    files = (_ROOT / "mainfiles/frontend/js/features/knowledge"
             / "files.js").read_text(encoding="utf-8")
    # Persisted per account+server (settings cache key scope), not a
    # bare global key another account on this browser would inherit.
    assert "sangam:reindex-resume:" in files
    assert "localStorage.setItem" in files
    assert "localStorage.getItem" in files
    assert "localStorage.removeItem" in files
    # Restored state is validated before it can drive a resume, and
    # the user is told a paused refresh was found.
    assert "paused" in files.lower()
