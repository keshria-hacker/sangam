"""P24-EXTRACT-RAG: adversarial extraction + RAG depth.

Failing-first fixtures from probing the Phase 23 tree: bare inline
runs dropped by the block walk, deeply nested pages refused whole,
cp1252/latin1-label decoding soup on several ingest paths and in
uploaded plain-text files, structured-data-only pages (FAQ/Recipe)
refused despite publishing their content, noscript fallback text
ignored, CJK text invisible to BM25, Latin letters NFKD does not
decompose (ø/æ/ł) never folding, abbreviation-dense sentence
splitting going quadratic, and a user separator regex hanging
chunking (nested-quantifier backtracking).
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest
from backend.document import extract_text
from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    split_sentences,
    tokenize,
)
from backend.ingest_url import decode_body
from backend.rag import chunk_text
from backend.web_extract import ExtractError, extract_html

URL = "https://example.com/page"


def _page(body: str, head: str = "") -> str:
    return f"<html><head><title>T</title>{head}</head><body>{body}</body></html>"


# ------------------------------------------------------- inline runs

def test_bare_inline_run_in_container_is_kept():
    html = _page("<div>lead <strong>bold words</strong> and "
                 "<a href='/x'>a link</a> trailing text here</div>"
                 "<p>" + "para words " * 10 + "</p>")
    md = extract_html(html, URL)["markdown"]
    assert "lead **bold words** and [a link](https://example.com/x) " \
           "trailing text here" in md


def test_span_only_article_is_not_empty():
    html = _page("<article><span>" + "word " * 40 + "</span></article>")
    assert extract_html(html, URL)["word_count"] == 40


def test_address_and_custom_element_text_kept():
    html = _page("<p>" + "intro words " * 10 + "</p>"
                 "<address>123 Main Street Springfield</address>"
                 "<my-card>custom element text here</my-card>")
    md = extract_html(html, URL)["markdown"]
    assert "123 Main Street Springfield" in md
    assert "custom element text here" in md


def test_figure_table_and_code_content_kept():
    html = _page("<p>" + "intro words " * 10 + "</p>"
                 "<figure><table><tr><th>A</th></tr>"
                 "<tr><td>cellvalue</td></tr></table>"
                 "<figcaption>Cap</figcaption></figure>"
                 "<figure><pre>codevalue()</pre>"
                 "<figcaption>Code cap</figcaption></figure>")
    md = extract_html(html, URL)["markdown"]
    assert "cellvalue" in md
    assert "codevalue()" in md


def test_hidden_class_and_opacity_zero_not_extracted():
    html = _page("<p>" + "visible words " * 10 + "</p>"
                 "<div class='hidden'><p>secret hidden text</p></div>"
                 "<div style='opacity: 0'><p>opacity zero text</p></div>")
    md = extract_html(html, URL)["markdown"]
    assert "secret hidden" not in md
    assert "opacity zero" not in md


# ----------------------------------------------------- deep nesting

def test_deeply_nested_page_flattened_not_refused():
    html = _page("<div>" * 3000 + "<p>" + "real content word " * 30
                 + "</p>" + "</div>" * 3000)
    result = extract_html(html, URL)
    assert "real content word" in result["markdown"]
    assert any("nested" in w for w in result["warnings"])


def test_deeply_nested_inline_text_kept():
    html = _page("<article>" + "<span>" * 800 + "word " * 40
                 + "</span>" * 800 + "</article>")
    assert extract_html(html, URL)["word_count"] == 40


# ---------------------------------------------------------- decoding

def test_latin1_label_decodes_as_windows_1252():
    # WHATWG: iso-8859-1 label means windows-1252 in browsers; the
    # 0x93/0x94 bytes are smart quotes, not control characters.
    text = decode_body("“smart” — café".encode("cp1252"), "iso-8859-1")
    assert text == "“smart” — café"


def test_declared_utf8_with_cp1252_bytes_recovers():
    text = decode_body("<p>“smart” café naïve</p>".encode("cp1252"),
                       "utf-8")
    assert "“smart” café naïve" in text
    assert "�" not in text


def test_meta_charset_beyond_4k_sniffed():
    body = (b"<!--" + b"x" * 5000 + b"--><meta charset=windows-1252>"
            b"<p>" + "“hi”".encode("cp1252") + b"</p>")
    assert "“hi”" in decode_body(body, "")


def test_quoted_charset_in_content_type():
    from backend.web_extract import _dispatch
    body = ("<html><body><p>" + "“word ”" * 30 + "</p></body></html>"
            ).encode("cp1252")
    result = _dispatch(body, 'text/html; charset="windows-1252"', URL)
    assert "“word”" in result["markdown"].replace(" ", "")


def test_uploaded_cp1252_text_file_keeps_characters(tmp_path: Path):
    path = tmp_path / "notes.txt"
    path.write_bytes("“smart” café — naïve résumé ".encode("cp1252") * 5)
    text = extract_text(path, "txt")
    assert "“smart” café — naïve résumé" in text


def test_uploaded_utf16_text_file_decodes(tmp_path: Path):
    path = tmp_path / "notes.md"
    path.write_bytes("# Title\n\nhéllo wörld plain text ".encode("utf-16"))
    text = extract_text(path, "md")
    assert "héllo wörld" in text
    assert "\x00" not in text


# ------------------------------------------- structured-data-first

def test_faq_structured_data_used_when_shell_empty():
    head = """<script type="application/ld+json">
    {"@type":"FAQPage","mainEntity":[
      {"@type":"Question","name":"How do I reset it?",
       "acceptedAnswer":{"@type":"Answer",
         "text":"Hold the button for ten seconds and then release it slowly."}},
      {"@type":"Question","name":"Where is the manual?",
       "acceptedAnswer":{"@type":"Answer",
         "text":"The manual ships in the box and is also on the support page."}}]}
    </script>"""
    html = _page('<div id="root"></div><script src="/a.js"></script>', head)
    result = extract_html(html, URL)
    assert "How do I reset it?" in result["markdown"]
    assert "Hold the button" in result["markdown"]
    assert any("structured data" in w for w in result["warnings"])


def test_recipe_structured_data_used_when_visible_thin():
    head = """<script type="application/ld+json">
    {"@type":"Recipe","name":"Tomato Soup",
     "description":"A simple weeknight soup for cold evenings at home.",
     "recipeIngredient":["2 tomatoes","1 onion","salt to taste"],
     "recipeInstructions":[
       {"@type":"HowToStep","text":"Chop everything finely."},
       {"@type":"HowToStep","text":"Simmer for twenty minutes and serve."}]}
    </script>"""
    result = extract_html(_page("<p>Soup</p>", head), URL)
    assert "2 tomatoes" in result["markdown"]
    assert "Simmer for twenty minutes" in result["markdown"]


def test_noscript_fallback_text_used_when_shell_empty():
    html = _page("<noscript><p>" + "fallback real content words " * 20
                 + "</p></noscript>"
                 '<div id="root"></div><script src="/a.js"></script>')
    result = extract_html(html, URL)
    assert "fallback real content" in result["markdown"]
    assert any("JavaScript" in w for w in result["warnings"])


def test_more_shell_mount_ids_warn():
    for mount in ("app-root", "___gatsby", "q-app"):
        html = _page(f'<div id="{mount}"></div>'
                     '<script src="/a.js"></script><p>'
                     + "teaser words here now " * 20 + "</p>")
        warnings = extract_html(html, URL)["warnings"]
        assert any("JavaScript" in w for w in warnings), mount


def test_loading_only_mount_is_a_shell():
    html = _page('<div id="root">Loading…</div>'
                 '<script src="/a.js"></script><p>'
                 + "teaser words here now " * 20 + "</p>")
    warnings = extract_html(html, URL)["warnings"]
    assert any("JavaScript" in w for w in warnings)


# ------------------------------------------------------------ search

def test_cjk_text_scores_in_bm25():
    scores = bm25_scores(
        "机器学习",
        ["机器学习是人工智能的分支，深度学习也是其中之一。",
         "今天天气很好，我们一起去公园玩耍吧。"])
    assert scores[0] > 0
    assert scores[1] == 0


def test_cjk_prefilter_clause_matches_substring():
    clause = keyword_where_document("机器学习")
    assert clause is not None
    # P28: spelling terms also carry a $regex clause.
    variants = [c["$contains"] for c in clause.get("$or", [clause])
                if "$contains" in c]
    assert any(v in "机器学习是人工智能的分支" for v in variants)


def test_non_decomposing_latin_letters_fold():
    # P30: the digraph spelling (Soeren) rides beside the fold.
    assert tokenize("Søren") == ["soren", "soeren"]
    assert tokenize("æther") == ["aether"]
    assert tokenize("Łódź") == ["lodz"]
    assert bm25_scores("soren", ["Søren wrote books"])[0] > 0
    clause = keyword_where_document("soren")
    # P28: spelling terms also carry a $regex clause.
    variants = [c["$contains"] for c in clause.get("$or", [clause])
                if "$contains" in c]
    assert any(v in "Søren wrote" for v in variants)


def test_split_sentences_abbreviation_dense_is_not_quadratic():
    text = "Dr. " * 20000 + "Smith went home. Then he slept."
    start = time.monotonic()
    sentences = split_sentences(text)
    assert time.monotonic() - start < 2.0
    assert sentences[-1] == "Then he slept."


# ----------------------------------------------------------- chunking

def test_separator_nested_quantifier_does_not_hang():
    start = time.monotonic()
    chunks = chunk_text("a" * 60 + "!", chunk_size=50, overlap=5,
                        mode="separator", separator="(a+)+$")
    assert time.monotonic() - start < 2.0
    assert chunks  # falls back, never raises, never hangs


def test_separator_legitimate_pattern_still_splits():
    text = "alpha section text\n---\nbeta section text\n---\ngamma text"
    chunks = chunk_text(text, chunk_size=200, overlap=10,
                        mode="separator", separator=r"\n---\n")
    assert len(chunks) == 1
    assert "beta section" in chunks[0]


def test_chunk_cr_only_paragraphs():
    chunks = chunk_text("para one is here\r\rpara two is here\r\r"
                        "para three is here", chunk_size=5, overlap=1)
    joined = " ".join(chunks)
    assert "\r" not in joined
    assert "para three" in joined


def test_chunk_nbsp_word_boundaries():
    text = ("word\u00a0" * 500).strip()
    chunks = chunk_text(text, chunk_size=50, overlap=5)
    assert chunks
    # No chunk begins mid-word (the overlap carry snaps to a boundary).
    assert all(c.startswith("word") for c in chunks)


def test_empty_page_still_honest_error():
    with pytest.raises(ExtractError):
        extract_html(_page("<p>hi</p>"), URL)
