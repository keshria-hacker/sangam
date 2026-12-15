"""P21-EXTRACT: extraction / knowledge / search depth.

Failing-first for: RAG chunking silently losing the tail of any
oversized paragraph (and separator-mode units past a silent cap,
sentence splits on abbreviations, heading splits inside code
fences), ASCII-only BM25 tokenisation (accented / non-Latin terms
invisible), duplicate candidates double-counted in RRF, citation
quotes truncated away from their evidence, valid HTML5 omitted end
tags (p/li/td/tr/dt/dd) collapsing structure, details/summary +
abbr/time/blockquote-cite semantics dropped, nested-table cell text
lost, URL-slug collisions deduping different pages as one, and
knowledge search applying limit before ranking/filtering so exact
matches and filtered matches beyond the first page vanish.
Local fixtures only; no live network.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.hybrid_retrieval import (  # noqa: E402
    best_quote,
    bm25_scores,
    query_term_coverage,
    rrf_fuse,
    tokenize,
)
from backend.ingest_url import slug_from_url  # noqa: E402
from backend.rag import chunk_text  # noqa: E402
from backend.web_extract import extract_html  # noqa: E402

PAD = "<p>" + " ".join(["word"] * 60) + "</p>"


def _page(body: str) -> str:
    return f"<html><head><title>T</title></head><body>{body}</body></html>"


# ------------------------------------------------------------ chunking
def test_oversized_paragraph_tail_is_not_lost():
    text = "alpha " * 2000 + "UNIQUEENDMARKER"
    chunks = chunk_text(text, chunk_size=100, overlap=10)
    assert any("UNIQUEENDMARKER" in c for c in chunks)
    assert all(len(c) <= 440 for c in chunks)


def test_oversized_paragraph_after_small_one_is_split_not_stuffed():
    text = "intro para here.\n\n" + "beta " * 2000 + "TAILMARKER"
    chunks = chunk_text(text, chunk_size=100, overlap=10)
    assert any("TAILMARKER" in c for c in chunks)
    assert all(len(c) <= 440 for c in chunks)
    assert "intro para here." in chunks[0]


def test_oversized_split_prefers_word_boundaries_and_keeps_overlap():
    text = " ".join(f"w{i:04d}" for i in range(600))
    chunks = chunk_text(text, chunk_size=50, overlap=10)
    words = set(text.split())
    for chunk in chunks:  # no word is cut in half
        assert set(chunk.split()) <= words
    # Overlap: the tail words of one chunk reappear in the next.
    assert set(chunks[0].split()[-3:]) & set(chunks[1].split())


def test_separator_mode_keeps_units_past_old_silent_cap():
    text = "|".join(f"item{i}" for i in range(6000))
    chunks = chunk_text(text, chunk_size=100, overlap=10,
                        mode="separator", separator=r"\|")
    assert any("item5999" in c for c in chunks)


def test_sentence_mode_keeps_abbreviations_together():
    text = ("Dr. Smith went to Washington D.C. He met Prof. Jones "
            "at 3.30 pm. They talked about e.g. budgets.")
    chunks = chunk_text(text, chunk_size=8, overlap=1, mode="sentence")
    joined = "\n".join(chunks)
    assert "Dr.\n" not in joined and "Prof.\n" not in joined
    assert any("Dr. Smith" in c for c in chunks)


def test_heading_mode_ignores_hash_lines_inside_code_fences():
    text = ("# Title\n\n```python\n# not a heading\nx = 1\n```\n\n"
            "body text here.\n\n# Second\n\nmore body.")
    chunks = chunk_text(text, chunk_size=12, overlap=1, mode="heading")
    assert not any(c.startswith("# not a heading") for c in chunks)
    assert any("# not a heading" in c for c in chunks)


# ------------------------------------------------------- hybrid search
def test_tokenize_keeps_unicode_and_folds_latin_accents():
    assert tokenize("Café naïve résumé") == ["cafe", "naive", "resume"]
    assert "नमस्ते" in tokenize("नमस्ते दुनिया")
    # P29-EXTRACT-RAG: parts kept, joined compound added.
    assert tokenize("snake_case HTTP2") == [
        "snake", "case", "http2", "snakecase"]


def test_bm25_and_coverage_find_accented_and_nonlatin_terms():
    docs = ["The café serves naïve painters", "plain other text",
            "नमस्ते दुनिया यह परीक्षण है"]
    assert bm25_scores("cafe naive", docs)[0] > 0
    assert bm25_scores("नमस्ते", docs)[2] > 0
    assert query_term_coverage("cafe", docs[0]) == 1.0


def test_rrf_duplicate_in_one_ranking_counted_once():
    cand = {"id": "f1_0", "text": "x", "file_id": "f1", "chunk_index": 0}
    fused = rrf_fuse([cand, dict(cand)], [])
    assert len(fused) == 1
    assert fused[0]["score"] == 1.0 / 61


def test_best_quote_window_contains_the_evidence():
    sentence = ("filler " * 120) + "the zebraquark result matters " \
        + ("more " * 60) + "end."
    quote = best_quote("zebraquark", sentence)
    assert "zebraquark" in quote
    assert quote in sentence  # still verbatim


# ------------------------------------------------------------ extractor
def test_omitted_end_tags_keep_paragraphs_and_list_items():
    out = extract_html(_page(
        f"<main><h1>Head</h1><p>First para {PAD[3:-4]}"
        f"<p>Second para {PAD[3:-4]}"
        "<ul><li>apple<li>banana<li>cherry</ul></main>"),
        "https://example.com/")
    assert "wordSecond" not in out["markdown"]
    assert [i["text"] for i in out["lists"][0]["items"]] == \
        ["apple", "banana", "cherry"]


def test_omitted_table_end_tags_keep_cells_and_rows():
    out = extract_html(_page(
        f"<main>{PAD}<table><tr><th>Name<th>Age"
        "<tr><td>Asha<td>30<tr><td>Bala<td>40</table></main>"),
        "https://example.com/")
    table = out["tables"][0]
    assert table["headers"] == ["Name", "Age"]
    assert table["rows"] == [["Asha", "30"], ["Bala", "40"]]


def test_omitted_definition_end_tags():
    out = extract_html(_page(
        f"<main>{PAD}<dl><dt>Alpha<dd>first<dt>Beta<dd>second</dl>"
        "</main>"), "https://example.com/")
    items = out["lists"][0]["items"]
    assert [i["text"] for i in items] == \
        ["Alpha: first", "Beta: second"] or \
        {"Alpha", "first", "Beta", "second"} <= \
        {w for i in items for w in i["text"].replace(":", " ").split()}


def test_details_summary_abbr_time_and_quote_cite_survive():
    out = extract_html(_page(
        f"<main>{PAD}<details><summary>More info</summary>"
        "<p>Hidden detail text.</p></details>"
        "<p>The <abbr title='World Health Organization'>WHO</abbr> "
        "met on <time datetime='2026-01-02'>Jan 2</time>.</p>"
        "<blockquote cite='https://example.com/orig'>"
        "<p>Quoted words.</p></blockquote></main>"),
        "https://example.com/")
    md = out["markdown"]
    assert "More info" in md and "Hidden detail" in md
    assert "World Health Organization" in md
    assert "2026-01-02" in md
    assert "https://example.com/orig" in md


def test_nested_table_cell_text_is_not_empty():
    out = extract_html(_page(
        f"<main>{PAD}<table><tr><th>Outer</th></tr>"
        "<tr><td><table><tr><td>inner1</td><td>inner2</td></tr>"
        "</table></td></tr></table></main>"), "https://example.com/")
    assert "inner1" in out["tables"][0]["rows"][0][0]


# ------------------------------------------------------------- importing
def test_slug_distinguishes_query_and_long_paths():
    a = slug_from_url("https://example.com/page?id=1")
    b = slug_from_url("https://example.com/page?id=2")
    assert a != b
    long_a = slug_from_url("https://example.com/" + "x" * 100 + "/a")
    long_b = slug_from_url("https://example.com/" + "x" * 100 + "/b")
    assert long_a != long_b
    # Plain URLs keep their historical readable slug.
    assert slug_from_url("https://example.com/docs/guide") == \
        "example.com-docs-guide.txt"


# ------------------------------------------------------ knowledge search
def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p21.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p21ext", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_files(tmp_path, rows):
    con = sqlite3.connect(tmp_path / "p21.db")
    for fid, name, body in rows:
        con.execute(
            "INSERT INTO uploaded_files (id, owner_id, deletion_pending,"
            " filename, stored_path, extension, size_bytes,"
            " extracted_text, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (fid, None, 0, name, "", "txt", 10, body,
             "2026-12-01 00:00:00"))
    con.commit()
    con.close()


def test_search_exact_filename_not_crowded_out_by_alphabet(tmp_path,
                                                            monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    rows = [(f"f{i:011d}", f"a{i:02d}-needle.txt", "needle body")
            for i in range(30)]
    rows.append(("fzzzzzzzzzz1", "needle.txt", "needle body"))
    _seed_files(tmp_path, rows)
    out = client.get("/api/knowledge/search",
                     params={"q": "needle.txt", "types": "document",
                             "limit": 5}, headers=headers).json()
    labels = [r["label"] for r in out["results"]]
    assert labels and labels[0] == "needle.txt"
    assert out["results"][0]["score"] == 3


def test_search_tag_filter_applies_before_limit(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    rows = [(f"g{i:011d}", f"b{i:02d}-topic.txt", "topic body")
            for i in range(30)]
    rows.append(("gzzzzzzzzzz1", "zz-topic.txt",
                 "---\ntype: note\ntags: [gardens]\n---\ntopic body"))
    _seed_files(tmp_path, rows)
    out = client.get("/api/knowledge/search",
                     params={"q": "topic", "types": "document",
                             "tag": "gardens", "limit": 5},
                     headers=headers).json()
    assert [r["label"] for r in out["results"]] == ["zz-topic.txt"]
