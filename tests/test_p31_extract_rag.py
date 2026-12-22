"""P31-EXTRACT-RAG: published form vs searched/cited form.

Failing-first probes on base eff22c31: PDF line-break hyphenation
(exam-\\nple) scored BM25 0 and was never prefetched; regular
English inflections (cats/cat, cities/city, running/run,
John's/John) never met; ordinals/number words (1st/first) and
unit/currency symbols (50%, 30°, Ω, ₹) never met their spelled
forms. Extraction dropped rel token lists (rel="alternate
canonical"), kept a javascript: canonical and silently took the
last of conflicting canonicals, ignored meta-refresh targets,
repeated authors/tags and Dublin Core/PRISM fields, attached an
og:image:alt to the wrong image, picked a Person/WebPage name
over the Article headline and never resolved JSON-LD @id
references, dropped RDFa, block MathML alttext, meaningful SVG
title/desc, open <dialog>, ruby readings and caption tracks, and
listed a <picture> fallback as a second image. Chunking emitted
heading-only chunks, split markdown tables mid-row without their
header, and split fenced code without its fence. Citation
validation refused quotes differing only in smart quotes,
whitespace, dash style or line-break hyphenation, ellipsis
quotes, and quotes spanning a named chunk range. x-user-defined
bytes decoded as Latin-1 soup instead of the browser PUA mapping.
"""
import pytest
from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    query_term_coverage,
    tokenize,
)
from backend.ingest_url import decode_body
from backend.rag import chunk_text, validate_citations
from backend.web_extract import ExtractError, extract_html

BODY = " ".join(
    ["The monsoon arrived over the hills and the river rose "
     "slowly through the green valley towns."] * 3)


def _score(query, doc):
    return bm25_scores(query, [doc, "unrelated zebra quantum"])[0]


def _prefetched(query, doc):
    import re
    clause = keyword_where_document(query)
    if clause is None:
        return False
    for part in clause.get("$or", [clause]):
        if "$contains" in part and part["$contains"] in doc:
            return True
        if "$regex" in part and re.search(part["$regex"], doc):
            return True
    return False


def _page(head="", body=None):
    return extract_html(
        f"<html><head><title>T</title>{head}</head>"
        f"<body><article><p>{body or BODY}</p></article></body></html>",
        "https://example.com/a/page")


# --- search: hyphenation, inflection, numbers, symbols -------------

def test_line_break_hyphenation_joins():
    assert _score("example", "the exam-\nple worked") > 0
    assert _score("information", "informa- \n  tion system") > 0
    assert _prefetched("example", "the exam-\nple worked")
    # The fragments stay searchable too (well-\nknown is both).
    assert _score("well known", "a well-\nknown fact") > 0
    assert _score("wellknown", "a well-\nknown fact") > 0
    # A hyphen before a capital is a compound, not hyphenation:
    # no invented joined word.
    assert "newyork" not in tokenize("New-\nYork city")


def test_regular_inflections_meet():
    pairs = [("cats", "cat sleeps"), ("cat", "cats sleep"),
             ("cities", "city lights"), ("city", "cities grow"),
             ("boxes", "box opens"), ("running", "run fast"),
             ("run", "running fast"), ("making", "make bread"),
             ("make", "making bread"), ("walked", "walk home"),
             ("studies", "study hard"), ("children", "child plays"),
             ("child", "children play"), ("feet", "foot steps"),
             ("john", "John's book"), ("quickly", "quick fox")]
    for query, doc in pairs:
        assert _score(query, doc) > 0, (query, doc)
        assert _prefetched(query, doc), (query, doc)
    # Guards: glass/news/bus do not stem into other words.
    assert "glas" not in tokenize("glass")
    assert "new" not in tokenize("news")
    assert _score("glass", "glas is not a word here") == 0
    # Coverage counts an inflection as one piece of evidence.
    assert query_term_coverage("cats sleep", "cat sleeps") == 1.0
    # ...and never inflates a half-covered query past the floor.
    assert query_term_coverage(
        "purple widgets", "Teal widgets production line") == 0.5


def test_ordinals_number_words_and_symbols_meet():
    pairs = [("1st", "first place"), ("first", "1st place"),
             ("second", "2nd prize"), ("3rd", "third prize"),
             ("50 percent", "50% done"), ("50%", "50 percent done"),
             ("30 degrees", "30° outside"),
             ("ohms", "10 Ω resistor"), ("angstrom", "5 Å wide"),
             ("rupees", "₹500 paid"), ("euros", "€50 paid"),
             ("pounds", "£50 paid"), ("dollars", "$50 paid")]
    for query, doc in pairs:
        assert _score(query, doc) > 0, (query, doc)
        assert _prefetched(query, doc), (query, doc)


# --- extraction metadata honesty ------------------------------------

def test_rel_token_lists_and_canonical_safety():
    out = _page('<link rel="alternate canonical" href="/canon">')
    assert out["metadata"]["canonical_url"] == \
        "https://example.com/canon"
    out = _page('<link rel="canonical" href="javascript:alert(1)">'
                '<meta property="og:url" content="javascript:x">'
                '<meta property="og:image" content="data:image/png,x">')
    assert out["metadata"]["canonical_url"] == ""
    assert "javascript" not in str(out["metadata"])
    assert not out["metadata"]["image"].startswith("data:")
    # Conflicting canonicals: first wins, conflict is stated.
    out = _page('<link rel="canonical" href="/one">'
                '<link rel="canonical" href="/two">')
    assert out["metadata"]["canonical_url"].endswith("/one")
    assert any("canonical" in w.lower() for w in out["warnings"])


def test_meta_refresh_is_stated_not_silent():
    out = _page('<meta http-equiv="refresh" content="5; url=/real">')
    assert out["metadata"]["redirect_url"] == "https://example.com/real"
    assert any("redirect" in w.lower() for w in out["warnings"])
    # A refresh-only shell names its target instead of "empty".
    with pytest.raises(ExtractError) as caught:
        extract_html(
            '<html><head><title>T</title><meta http-equiv="refresh" '
            'content="0;url=https://example.com/real"></head>'
            '<body><p>Redirecting</p></body></html>',
            "https://example.com/a")
    assert "example.com/real" in str(caught.value)


def test_repeated_and_scholarly_metadata():
    out = _page(
        '<meta name="author" content="Asha Rao">'
        '<meta name="author" content="Bala Rao">'
        '<meta property="article:tag" content="rain">'
        '<meta property="article:tag" content="river">')
    assert out["metadata"]["author"] == "Asha Rao, Bala Rao"
    assert out["metadata"]["keywords"] == ["rain", "river"]
    out = _page(
        '<meta name="DC.creator" content="Meera Rao">'
        '<meta name="DC.date.issued" content="2025-03-04">'
        '<meta name="DC.subject" content="monsoon; rivers">')
    assert out["metadata"]["author"] == "Meera Rao"
    assert out["metadata"]["published"] == "2025-03-04"
    assert out["metadata"]["keywords"] == ["monsoon", "rivers"]


def test_og_image_alt_belongs_to_its_image():
    out = _page('<meta property="og:image" content="/a.jpg">'
                '<meta property="og:image" content="/b.jpg">'
                '<meta property="og:image:alt" content="Alt B">')
    assert out["metadata"]["image"].endswith("/a.jpg")
    assert out["metadata"]["open_graph"].get("image:alt") != "Alt B"


def test_jsonld_id_refs_and_content_entity_preference():
    html = (
        '<html><head><script type="application/ld+json">'
        '{"@graph":['
        '{"@type":"Person","@id":"#author","name":"Meera Rao"},'
        '{"@type":"WebPage","name":"Page Name"},'
        '{"@type":"Article","headline":"Real Headline",'
        f'"articleBody":"{BODY}",'
        '"author":{"@id":"#author"},'
        '"datePublished":"2026-01-02"}]}'
        '</script></head><body><div></div></body></html>')
    out = extract_html(html, "https://example.com/a")
    assert out["title"] == "Real Headline"
    assert out["metadata"]["author"] == "Meera Rao"
    assert out["metadata"]["type"] == "Article"
    # A list of authors is joined, not truncated to the first.
    html = (
        '<html><head><script type="application/ld+json">'
        '{"@type":"Article","headline":"H",'
        f'"articleBody":"{BODY}",'
        '"author":[{"@type":"Person","name":"Asha"},'
        '{"@type":"Person","name":"Bala"}]}'
        '</script></head><body><div></div></body></html>')
    out = extract_html(html, "https://example.com/a")
    assert out["metadata"]["author"] == "Asha, Bala"


def test_rdfa_structured_data():
    out = extract_html(
        '<html><head><title>T</title></head><body>'
        '<div vocab="https://schema.org/" typeof="Article">'
        '<h1 property="headline">RDFa Headline Here</h1>'
        f'<p property="articleBody">{BODY}</p>'
        '<span property="author">Meera Rao</span>'
        '<meta property="datePublished" content="2026-02-03">'
        '</div></body></html>', "https://example.com/a")
    assert out["structured_data"]
    assert out["structured_data"][0]["@type"] == "Article"
    assert out["metadata"]["author"] == "Meera Rao"
    assert out["metadata"]["published"] == "2026-02-03"


def test_accessible_embedded_text():
    out = _page(body=BODY + '</p><math alttext="E equals m c squared">'
                '<mi>E</mi></math><p>After the formula text.')
    assert "E equals m c squared" in out["markdown"]
    out = _page(body=BODY + '</p><svg><title>Rainfall chart</title>'
                '<desc>Rainfall rose sharply in July</desc></svg>'
                '<p>After the chart text.')
    assert "Rainfall rose sharply in July" in out["markdown"]
    out = _page(body=BODY + '</p><dialog open><p>Open dialog notice '
                'for readers.</p></dialog><dialog><p>Closed dialog '
                'secret.</p></dialog><p>After dialogs.')
    assert "Open dialog notice" in out["markdown"]
    assert "Closed dialog secret" not in out["markdown"]
    out = _page(body=BODY + ' <ruby>漢<rt>kan</rt>字<rt>ji</rt></ruby>')
    assert "漢 (kan) 字 (ji)" in out["markdown"]


def test_picture_and_caption_track():
    out = _page(body=BODY + '</p><picture>'
                '<source srcset="/wide.jpg 1200w">'
                '<img src="/fallback.jpg" alt="Scene"></picture>'
                '<video src="/v.mp4"><track kind="captions" '
                'src="/caps.vtt" srclang="en" label="English">'
                '</video><p>After media.')
    assert [i["url"] for i in out["images"]] == \
        ["https://example.com/wide.jpg"]
    assert any(link["url"].endswith("/caps.vtt")
               and link["kind"] == "captions"
               for link in out["links"])


def test_x_user_defined_charset():
    text = decode_body(bytes([0x80, 0x81, 0x9F]) + b" hello",
                       "x-user-defined")
    assert text == "\uf780\uf781\uf79f hello"


# --- chunking context ------------------------------------------------

def test_heading_not_alone_and_table_header_repeats():
    table = ("# Rain\n\n| Month | Rain |\n|---|---|\n" + "\n".join(
        f"| Month{i} | {i * 10} |" for i in range(60)))
    chunks = chunk_text(table, chunk_size=50, overlap=5)
    assert chunks[0].startswith("# Rain")
    assert "| Month | Rain |" in chunks[0]
    for chunk in chunks[1:]:
        # P38: the heading rides on every piece above the
        # repeated header, like a fence prefix.
        assert chunk.startswith("# Rain\n| Month | Rain |"), \
            chunk[:80]
        # No chunk starts mid-row.
        assert not chunk.splitlines()[3].strip()[0].isdigit()
    rows = [line for chunk in chunks for line in chunk.splitlines()
            if line.startswith("| Month") and "Rain" not in line]
    assert len(set(rows)) == 60  # every row present, none invented


def test_fenced_code_chunks_keep_their_fence():
    code = "```python\n" + "\n".join(
        f"value_{i} = compute({i})" for i in range(80)) + "\n```"
    chunks = chunk_text(code, chunk_size=50, overlap=5)
    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.startswith("```python"), chunk[:60]
        assert chunk.rstrip().endswith("```"), chunk[-60:]
    assert "value_79 = compute(79)" in chunks[-1]


# --- citation validation ---------------------------------------------

def _cite(quote, chunks, **extra):
    return validate_citations(
        [{"quote": quote, **extra}], chunks)


def test_citation_normalised_matching_is_honest():
    chunks = [{"file_id": "f", "chunk_index": 0,
               "text": "He said \u201cthe river\u00a0rose\u201d "
                       "slowly\u2014through the exam-\nple valley."}]
    out = _cite('"the river rose" slowly-through the example valley',
                chunks)
    assert out["valid"] is True
    # Normalised is not claimed as verbatim-exact.
    assert out["citations"][0]["exact"] is False
    assert out["citations"][0]["match"] == "normalized"
    # A genuinely different quote still fails.
    assert _cite("the river fell quickly today", chunks)["valid"] \
        is False


def test_citation_ellipsis_and_chunk_range():
    chunks = [{"file_id": "f", "chunk_index": 0,
               "text": "the river rose slowly"},
              {"file_id": "f", "chunk_index": 1,
               "text": "through the green valley towns"}]
    out = _cite("rose slowly through the green", chunks,
                file_id="f", chunk_index=0, chunk_index_end=1)
    assert out["valid"] is True
    # Without the range, the named chunk alone does not prove it.
    out = _cite("rose slowly through the green", chunks,
                file_id="f", chunk_index=0)
    assert out["valid"] is False
    # Ellipsis quote: both sides must appear, in order.
    out = _cite("the river rose ... green valley", chunks)
    assert out["valid"] is True
    out = _cite("green valley ... the river rose", chunks)
    assert out["valid"] is False
    # A reversed range is not a range.
    out = _cite("rose slowly through the green", chunks,
                file_id="f", chunk_index=1, chunk_index_end=0)
    assert out["valid"] is False
