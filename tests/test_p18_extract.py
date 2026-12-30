"""P18-EXTRACT: structured extraction depth (local, provider-free).

Failing-first for: spreadsheet-ready tables (caption, spans, CSV,
records), JSON-LD / OpenGraph / feed discovery metadata, structured
nested lists, link kinds, image srcset/captions, heading anchors,
code-block languages, and feed / PDF / CSV / JSON document URLs that
P17 refused as unsupported. No live network: fixtures + the fake
``_fetch_once`` seam from P17.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest
from backend.web_extract import ExtractError, extract_html, extract_url

RICH = """<!doctype html>
<html lang="en"><head>
<title>Market Prices</title>
<meta property="og:type" content="article">
<meta property="og:locale" content="en_IN">
<meta property="og:image" content="/img/market.jpg">
<meta property="article:modified_time" content="2026-07-02T10:00:00+05:30">
<meta name="keywords" content="monsoon, prices, vegetables">
<meta name="twitter:card" content="summary_large_image">
<link rel="alternate" type="application/rss+xml" title="Market feed" href="/feed.xml">
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"Article","headline":"Market Prices",
 "author":{"@type":"Person","name":"Asha Verma"},
 "datePublished":"2026-07-01T08:00:00+05:30",
 "description":"Weekly vegetable prices."}
</script>
<script type="application/ld+json">{not json</script>
</head><body><article>
<h1 id="top">Market Prices</h1>
<p>Weekly prices from the morning market, gathered by hand so every
household can plan the week without guessing at the stall.</p>
<h2 id="veg">Vegetables</h2>
<table><caption>Vegetable prices, rupees per kilo</caption>
<thead><tr><th>Item</th><th colspan="2">Price</th></tr></thead>
<tbody>
<tr><td rowspan="2">Tomato</td><td>40</td><td>"desi", ripe</td></tr>
<tr><td>55</td><td>hybrid</td></tr>
<tr><td>Onion</td><td>30</td><td>dry</td></tr>
</tbody></table>
<ul><li>Fruit<ul><li>Mango</li><li>Banana</li></ul></li>
<li><input type="checkbox" checked> Buy greens</li>
<li><input type="checkbox"> Buy rice</li></ul>
<ol><li>First step</li><li>Second step</li></ol>
<dl><dt>Desi</dt><dd>Local variety</dd></dl>
<pre><code class="language-python">print("namaste")</code></pre>
<p>Write to <a href="mailto:asha@example.com">Asha</a>, call
<a href="tel:+919999999999">the stall</a>, see
<a href="https://other.example.org/guide" rel="noopener external" title="Guide">the guide</a>
and <a href="/local">local notes</a>.</p>
<figure><img data-src="/img/lazy.jpg" srcset="/img/small.jpg 400w, /img/big.jpg 1200w"
 alt="Stalls" width="1200" height="800"><figcaption>Morning stalls</figcaption></figure>
</article>
<aside class="sidebar"><a href="/promo">Promo link</a></aside>
</body></html>"""


def test_metadata_depth_jsonld_og_feeds():
    out = extract_html(RICH, "https://example.com/market")
    assert out["kind"] == "page"
    meta = out["metadata"]
    assert meta["type"] == "article"
    assert meta["locale"] == "en_IN"
    assert meta["image"] == "https://example.com/img/market.jpg"
    assert meta["modified"].startswith("2026-07-02")
    assert meta["keywords"] == ["monsoon", "prices", "vegetables"]
    assert meta["open_graph"]["type"] == "article"
    assert meta["twitter"]["card"] == "summary_large_image"
    # Author / date / description fall back to JSON-LD when meta tags
    # do not state them.
    assert meta["author"] == "Asha Verma"
    assert meta["published"].startswith("2026-07-01")
    assert meta["description"] == "Weekly vegetable prices."
    assert out["feeds"] == [{
        "title": "Market feed", "url": "https://example.com/feed.xml",
        "type": "application/rss+xml"}]
    assert len(out["structured_data"]) == 1
    assert out["structured_data"][0]["@type"] == "Article"
    assert any("structured data" in w.lower() for w in out["warnings"])


def test_table_spans_caption_csv_records():
    out = extract_html(RICH, "https://example.com/market")
    table = out["tables"][0]
    assert table["caption"] == "Vegetable prices, rupees per kilo"
    assert table["headers"] == ["Item", "Price", "Price"]
    assert table["rows"][0] == ["Tomato", "40", '"desi", ripe']
    assert table["rows"][1] == ["Tomato", "55", "hybrid"]  # rowspan filled
    assert table["row_count"] == 3
    assert table["column_count"] == 3
    assert table["truncated"] is False
    # Spreadsheet-ready: duplicate headers disambiguated in records,
    # CSV properly quoted.
    assert table["records"][0] == {
        "Item": "Tomato", "Price": "40", "Price_2": '"desi", ripe'}
    assert '"""desi"", ripe"' in table["csv"]
    assert table["csv"].splitlines()[0] == "Item,Price,Price"
    assert "Vegetable prices" in out["markdown"]


def test_table_without_header_row_keeps_all_rows():
    html = ("<html><head><title>T</title></head><body><article>"
            "<h1>Scores</h1><p>" + " ".join(["word"] * 40) + "</p>"
            "<table><tr><td>Asha</td><td>9</td></tr>"
            "<tr><td>Ravi</td><td>7</td></tr></table>"
            "</article></body></html>")
    out = extract_html(html, "https://example.com/scores")
    table = out["tables"][0]
    assert table["headers"] == []
    assert table["rows"] == [["Asha", "9"], ["Ravi", "7"]]
    assert table["records"] == [
        {"column_1": "Asha", "column_2": "9"},
        {"column_1": "Ravi", "column_2": "7"}]
    assert "| Asha | 9 |" in out["markdown"]


def test_structured_lists_nested_task_and_definitions():
    out = extract_html(RICH, "https://example.com/market")
    lists = out["lists"]
    fruit = lists[0]
    assert fruit["ordered"] is False
    assert fruit["items"][0]["text"] == "Fruit"
    assert [c["text"] for c in fruit["items"][0]["children"]] == [
        "Mango", "Banana"]
    assert fruit["items"][1] == {
        "text": "Buy greens", "checked": True, "children": []}
    assert fruit["items"][2]["checked"] is False
    assert lists[1]["ordered"] is True
    assert [i["text"] for i in lists[1]["items"]] == [
        "First step", "Second step"]
    assert lists[2]["items"][0]["text"] == "Desi: Local variety"
    md = out["markdown"]
    assert "- Fruit\n  - Mango" in md
    assert "- [x] Buy greens" in md
    assert "- [ ] Buy rice" in md
    assert "**Desi**: Local variety" in md


def test_links_images_headings_code_depth():
    out = extract_html(RICH, "https://example.com/market")
    by_url = {link["url"]: link for link in out["links"]}
    assert by_url["mailto:asha@example.com"]["kind"] == "email"
    assert by_url["tel:+919999999999"]["kind"] == "phone"
    ext = by_url["https://other.example.org/guide"]
    assert ext["kind"] == "external"
    assert ext["rel"] == ["noopener", "external"]
    assert ext["title"] == "Guide"
    assert by_url["https://example.com/local"]["kind"] == "internal"
    # Boilerplate descendants never leak into links.
    assert "https://example.com/promo" not in by_url
    image = out["images"][0]
    assert image["url"] == "https://example.com/img/big.jpg"  # largest srcset
    assert image["caption"] == "Morning stalls"
    assert image["width"] == 1200 and image["height"] == 800
    assert out["headings"][1] == {
        "level": 2, "text": "Vegetables", "id": "veg",
        "url": "https://example.com/market#veg"}
    assert out["code_blocks"] == [
        {"language": "python", "code": 'print("namaste")'}]
    assert "```python" in out["markdown"]
    assert out["entries"] == []


# ------------------------------------------------------------- documents

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<title>Example Journal</title><link>https://example.com/</link>
<description>Notes on gardens.</description>
<item><title>Monsoon Gardens</title>
<link>https://example.com/monsoon</link>
<pubDate>Wed, 01 Jul 2026 09:00:00 +0530</pubDate>
<description>&lt;p&gt;Rain &amp;amp; pots.&lt;/p&gt;</description></item>
<item><title>Soil Guide</title><link>https://example.com/soil</link>
<description>Mixing soil well.</description></item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<title>Atom Notes</title><subtitle>Small notes.</subtitle>
<entry><title>First Note</title>
<link rel="alternate" href="https://example.com/first"/>
<published>2026-07-01T09:00:00+05:30</published>
<author><name>Meera Rao</name></author>
<summary>A short summary.</summary></entry>
</feed>"""


def _fake_fetch(pages):
    async def _fetch(url, max_bytes):
        if url in pages:
            return pages[url]
        return 404, {}, b""
    return _fetch


def _run_url(monkeypatch, pages, url):
    import backend.web_extract as wx

    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    return asyncio.run(extract_url(url))


def test_rss_and_atom_feed_extraction(monkeypatch):
    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/feed.xml": (
                 200, {"content-type": "application/rss+xml"}, RSS.encode()),
             "https://example.com/atom.xml": (
                 200, {"content-type": "application/atom+xml"}, ATOM.encode())}
    out = _run_url(monkeypatch, pages, "https://example.com/feed.xml")
    assert out["kind"] == "feed"
    assert out["title"] == "Example Journal"
    assert out["metadata"]["description"] == "Notes on gardens."
    assert out["entries"][0]["title"] == "Monsoon Gardens"
    assert out["entries"][0]["url"] == "https://example.com/monsoon"
    assert out["entries"][0]["published"].startswith("Wed, 01 Jul 2026")
    assert out["entries"][0]["summary"] == "Rain & pots."
    assert "[Monsoon Gardens](https://example.com/monsoon)" in out["markdown"]
    out = _run_url(monkeypatch, pages, "https://example.com/atom.xml")
    assert out["title"] == "Atom Notes"
    assert out["entries"][0]["author"] == "Meera Rao"
    assert out["entries"][0]["url"] == "https://example.com/first"


def test_feed_xxe_doctype_refused(monkeypatch):
    evil = ('<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY x SYSTEM '
            '"file:///etc/passwd">]><rss><channel><title>&x;</title>'
            "</channel></rss>")
    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/feed.xml": (
                 200, {"content-type": "application/rss+xml"}, evil.encode())}
    with pytest.raises(ExtractError):
        _run_url(monkeypatch, pages, "https://example.com/feed.xml")


def test_json_feed_and_generic_json(monkeypatch):
    feed = ('{"version":"https://jsonfeed.org/version/1.1","title":"JSON Notes",'
            '"items":[{"id":"1","url":"https://example.com/a","title":"Alpha",'
            '"content_text":"First body.","date_published":"2026-07-01T09:00:00Z"}]}')
    generic = '{"name":"Widget","price":42,"tags":["small","round"]}'
    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/feed.json": (
                 200, {"content-type": "application/feed+json"}, feed.encode()),
             "https://example.com/data.json": (
                 200, {"content-type": "application/json"}, generic.encode())}
    out = _run_url(monkeypatch, pages, "https://example.com/feed.json")
    assert out["kind"] == "feed"
    assert out["entries"][0]["title"] == "Alpha"
    assert out["entries"][0]["summary"] == "First body."
    out = _run_url(monkeypatch, pages, "https://example.com/data.json")
    assert out["kind"] == "json"
    assert out["title"] == "Widget"
    assert out["structured_data"][0]["price"] == 42
    assert "```json" in out["markdown"]


def test_csv_url_becomes_spreadsheet_table(monkeypatch):
    body = 'Item,Price,Note\nTomato,40,"desi, ripe"\nOnion,30\n'
    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/prices.csv": (
                 200, {"content-type": "text/csv"}, body.encode())}
    out = _run_url(monkeypatch, pages, "https://example.com/prices.csv")
    assert out["kind"] == "csv"
    table = out["tables"][0]
    assert table["headers"] == ["Item", "Price", "Note"]
    assert table["records"][0]["Note"] == "desi, ripe"
    assert table["rows"][1] == ["Onion", "30", ""]  # ragged row padded
    assert any("ragged" in w.lower() or "short" in w.lower()
               for w in out["warnings"])
    assert "| Tomato | 40 |" in out["markdown"]


def _minimal_pdf(text: str) -> bytes:
    stream = f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Title (Garden Notes) /Author (Meera Rao) >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R "
            f"/Info 6 0 R >>\nstartxref\n{xref}\n%%EOF").encode()
    return bytes(out)


def test_pdf_url_structured_extraction(monkeypatch):
    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/notes.pdf": (
                 200, {"content-type": "application/pdf"},
                 _minimal_pdf("Monsoon gardens drink the rain"))}
    out = _run_url(monkeypatch, pages, "https://example.com/notes.pdf")
    assert out["kind"] == "pdf"
    assert out["title"] == "Garden Notes"
    assert out["metadata"]["author"] == "Meera Rao"
    assert "Monsoon gardens drink the rain" in out["markdown"]
    assert out["word_count"] >= 5


def test_pdf_without_text_is_honest_error(monkeypatch):
    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/scan.pdf": (
                 200, {"content-type": "application/pdf"}, _minimal_pdf(""))}
    with pytest.raises(ExtractError) as exc:
        _run_url(monkeypatch, pages, "https://example.com/scan.pdf")
    assert exc.value.kind == "empty"
    assert "scan" in str(exc.value).lower() or "text" in str(exc.value).lower()


def test_octet_stream_sniffed_by_extension(monkeypatch):
    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/feed.xml": (
                 200, {"content-type": "application/octet-stream"},
                 RSS.encode())}
    out = _run_url(monkeypatch, pages, "https://example.com/feed.xml")
    assert out["kind"] == "feed"


# ------------------------------------------------------- tool + UI surface

def test_agent_tool_returns_depth_fields(monkeypatch):
    import backend.web_extract as wx
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import extract_web_page_handler
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS

    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/feed.xml": (
                 200, {"content-type": "application/rss+xml"}, RSS.encode())}
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    token = tool_owner_id.set("user-1")
    try:
        out = asyncio.run(extract_web_page_handler(
            "https://example.com/feed.xml"))
    finally:
        tool_owner_id.reset(token)
    assert out["ok"] is True
    assert out["kind"] == "feed"
    assert out["entries"][0]["title"] == "Monsoon Gardens"
    schema = TOOL_RESULT_SCHEMAS["extract_web_page"]
    for field in ("kind", "lists", "entries", "feeds", "warnings"):
        assert field in schema["properties"]
        assert field in schema["required"]


def test_knowledge_preview_offers_table_csv_download():
    js = (_ROOT / "mainfiles/frontend/js/features/knowledge/knowledge.js"
          ).read_text(encoding="utf-8")
    assert "Download table" in js and ".csv" in js
    assert "entries" in js  # feed entries shown in the preview


def test_deeply_nested_markup_is_flattened_not_refused():
    # P24-EXTRACT-RAG: the parser flattens past a depth cap and
    # keeps the text (with a stated warning) instead of refusing
    # the whole page — Word/email HTML nests this deep around
    # real content. The honest-error contract this pin used to
    # assert is deliberately superseded.
    html = ("<html><body><article>" + "<div>" * 3000
            + "<p>" + " ".join(["word"] * 40) + "</p>"
            + "</div>" * 3000 + "</article></body></html>")
    result = extract_html(html, "https://example.com/deep")
    assert result["word_count"] == 40
    assert any("nested" in w for w in result["warnings"])
