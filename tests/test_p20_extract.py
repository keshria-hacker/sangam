"""P20-EXTRACT: structured extraction depth beyond P17/P18.

Failing-first for unseen real-world shapes: listing pages with many
articles, article-header boilerplate false positives, template /
screen-reader-only ghosts, comma-bearing srcset URLs, ordered-list
start/value and multi-definition lists, multi-row table headers and
tfoot totals, inline semantics (sub/sup/del/mark/q/math), video/audio
media, microdata + citation_* + hreflang/license metadata, JSON-LD
with type parameters and a full articleBody, charset declared only
in the document (HTML meta / XML declaration), feed field priority
(full content vs teaser, published vs updated) with categories and
enclosures, sitemap / OPML / Markdown documents, CSV BOM + leading
comments, PDF blank-page honesty + outline, and caps stated in
warnings instead of silently dropped. No live network.
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.web_extract import extract_html, extract_url

PAD = "<p>" + " ".join(["word"] * 60) + "</p>"


def _page(body: str, head: str = "<title>T</title>") -> str:
    return f"<html><head>{head}</head><body>{body}</body></html>"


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


def _serve(monkeypatch, url, content_type, body):
    pages = {"https://example.com/robots.txt": (404, {}, b""),
             url: (200, {"content-type": content_type}, body)}
    return _run_url(monkeypatch, pages, url)


# --------------------------------------------------------------- HTML shape

def test_listing_page_keeps_every_article():
    posts = "".join(
        f"<article><h2>Post {i}</h2><p>{'alpha ' * 40}</p></article>"
        for i in range(3))
    out = extract_html(_page(posts), "https://example.com/")
    assert [h["text"] for h in out["headings"]] == ["Post 0", "Post 1", "Post 2"]
    assert out["markdown"].count("Post ") == 3


def test_dominant_article_still_wins_over_related_cards():
    main = f"<article><h1>Main Story</h1><p>{'story ' * 300}</p></article>"
    card = f"<article><h2>Related Card</h2><p>{'card ' * 40}</p></article>"
    out = extract_html(_page(main + card), "https://example.com/a")
    assert "Main Story" in out["markdown"]
    assert "Related Card" not in out["markdown"]


def test_article_header_and_commentary_are_not_boilerplate():
    body = ("<article><div class='article-header'><h1>Real Title</h1>"
            "<p>By Asha, Monday</p></div>"
            f"<div class='commentary'>{PAD}</div>"
            "<div class='share-buttons'><a href='/share'>Share this</a></div>"
            "<template><p>TEMPLATE GHOST should never appear here</p></template>"
            "<span class='sr-only'>screen reader only label</span>"
            "<span class='visually-hidden'>also only for screen readers</span>"
            "</article>")
    out = extract_html(_page(body), "https://example.com/a")
    assert "Real Title" in out["markdown"]
    assert "By Asha" in out["markdown"]
    assert "word" in out["markdown"]  # commentary kept
    assert "Share this" not in out["markdown"]  # real boilerplate still gone
    assert "TEMPLATE GHOST" not in out["markdown"]
    assert "screen reader only" not in out["markdown"]
    assert "also only for screen readers" not in out["markdown"]


def test_srcset_urls_may_contain_commas():
    body = (f"<article>{PAD}<img alt='Stalls' srcset='"
            "https://cdn.example.com/w_400,h_300/a.jpg 400w, "
            "https://cdn.example.com/w_1200,h_900/a.jpg 1200w'></article>")
    out = extract_html(_page(body), "https://example.com/a")
    assert out["images"][0]["url"] == \
        "https://cdn.example.com/w_1200,h_900/a.jpg"
    assert "w_1200,h_900/a.jpg" in out["markdown"]


def test_ordered_list_start_value_and_definition_lists():
    body = (f"<article>{PAD}<ol start='5'><li>five</li>"
            "<li value='9'>nine</li><li>ten</li></ol>"
            "<dl><dt>Term</dt><dd>first definition</dd>"
            "<dd>second definition</dd></dl></article>")
    out = extract_html(_page(body), "https://example.com/a")
    assert "5. five" in out["markdown"]
    assert "9. nine" in out["markdown"]
    assert "10. ten" in out["markdown"]
    assert "- **Term**: first definition" in out["markdown"]
    assert "- **Term**: second definition" in out["markdown"]
    texts = [i["text"] for lst in out["lists"] for i in lst["items"]]
    assert "Term: second definition" in texts


def test_table_group_header_and_footer_totals():
    body = (f"<article>{PAD}<table>"
            "<thead><tr><th colspan='2'>Prices</th></tr>"
            "<tr><th>Item</th><th>Qty</th></tr></thead>"
            "<tbody><tr><td>Apple</td><td>3</td></tr>"
            "<tr><td>Pear</td><td>2</td></tr></tbody>"
            "<tfoot><tr><td>Total</td><td>5</td></tr></tfoot>"
            "</table></article>")
    out = extract_html(_page(body), "https://example.com/a")
    table = out["tables"][0]
    assert table["headers"] == ["Prices: Item", "Prices: Qty"]
    assert table["rows"] == [["Apple", "3"], ["Pear", "2"]]
    assert table["footer_rows"] == [["Total", "5"]]
    assert table["records"][0]["Prices: Item"] == "Apple"
    assert "Total" in out["markdown"]  # footer still readable in text


def test_inline_semantics_math_and_media():
    body = (f"<article>{PAD}"
            "<p>H<sub>2</sub>O and x<sup>2</sup> <del>old price</del> "
            "<mark>key point</mark> <q>quoted words</q></p>"
            "<p><math><annotation encoding='application/x-tex'>"
            "E=mc^2</annotation></math></p>"
            "<video poster='/poster.jpg'><source src='/clip.mp4' "
            "type='video/mp4'></video>"
            "<audio src='/talk.mp3'></audio></article>")
    out = extract_html(_page(body), "https://example.com/a")
    md = out["markdown"]
    assert "H~2~O" in md and "x^2^" in md
    assert "~~old price~~" in md and "==key point==" in md
    assert "quoted words" in md and ("“" in md or '"' in md)
    assert "$E=mc^2$" in md
    kinds = {link["kind"]: link["url"] for link in out["links"]}
    assert kinds.get("video") == "https://example.com/clip.mp4"
    assert kinds.get("audio") == "https://example.com/talk.mp3"
    assert any(img["url"].endswith("/poster.jpg") for img in out["images"])


def test_microdata_citation_and_alternate_metadata():
    head = ("<title>Paper</title>"
            "<meta name='citation_author' content='Dr Rao'>"
            "<meta name='citation_author' content='Dr Iyer'>"
            "<meta name='citation_publication_date' content='2025-03-04'>"
            "<meta name='citation_pdf_url' content='https://example.com/p.pdf'>"
            "<link rel='alternate' hreflang='hi' href='/hi/paper'>"
            "<link rel='license' href='https://example.com/license'>"
            "<script type='application/ld+json; charset=utf-8'>"
            '{"@type":"Article","headline":"Paper"}</script>')
    body = (f"<article>{PAD}<div itemscope "
            "itemtype='https://schema.org/Product'>"
            "<span itemprop='name'>Widget</span>"
            "<span itemprop='price' content='499'>Rs 499</span></div></article>")
    out = extract_html(_page(body, head), "https://example.com/paper")
    meta = out["metadata"]
    assert meta["author"] == "Dr Rao, Dr Iyer"
    assert meta["published"] == "2025-03-04"
    assert meta["pdf_url"] == "https://example.com/p.pdf"
    assert meta["license_url"] == "https://example.com/license"
    assert meta["alternates"] == [
        {"language": "hi", "url": "https://example.com/hi/paper"}]
    types = [item.get("@type") for item in out["structured_data"]]
    assert "Article" in types  # ld+json with type parameters parsed
    product = next(i for i in out["structured_data"]
                   if i.get("@type") == "Product")
    assert product["name"] == "Widget" and product["price"] == "499"


def test_jsonld_article_body_is_full_text_not_paywall_preview():
    body_text = " ".join(["story"] * 200)
    head = ("<title>Big Story</title><script type='application/ld+json'>"
            '{"@type":"NewsArticle","headline":"Big Story",'
            '"isAccessibleForFree":false,"articleBody":"'
            + body_text + '"}</script>')
    body = ("<article><p>Preview only.</p>"
            "<p>Subscribe to continue reading</p></article>")
    out = extract_html(_page(body, head), "https://example.com/story")
    assert out["word_count"] >= 200
    assert any("structured data" in w for w in out["warnings"])


def test_caps_are_stated_in_warnings():
    links = "".join(f"<a href='/p{i}'>link {i}</a> " for i in range(250))
    body = f"<article>{PAD}<p>{links}</p></article>"
    out = extract_html(_page(body), "https://example.com/a")
    assert len(out["links"]) == 200
    assert any("250" in w and "link" in w.lower() for w in out["warnings"])


# ------------------------------------------------------------ charset honesty

def test_html_charset_from_meta_when_header_silent(monkeypatch):
    body = (b"<html><head><meta charset='windows-1252'>"
            b"<title>Caf\xe9</title></head><body><article><p>"
            + b"mot " * 60 + b"\x93quoted\x94 caf\xe9</p>"
            b"</article></body></html>")
    out = _serve(monkeypatch, "https://example.com/cafe", "text/html", body)
    assert out["title"] == "Café"
    assert "“quoted” café" in out["markdown"]


def test_feed_charset_from_xml_declaration(monkeypatch):
    body = (b'<?xml version="1.0" encoding="ISO-8859-1"?>'
            b'<rss version="2.0"><channel><title>Caf\xe9 feed</title>'
            b'<description>d</description><item><title>caf\xe9 item</title>'
            b'<link>https://example.com/1</link></item></channel></rss>')
    out = _serve(monkeypatch, "https://example.com/feed",
                 "application/rss+xml", body)
    assert out["title"] == "Café feed"
    assert out["entries"][0]["title"] == "café item"


# ------------------------------------------------------------ feeds/documents

def test_feed_full_content_categories_and_enclosures(monkeypatch):
    rss = ('<rss version="2.0" '
           'xmlns:content="http://purl.org/rss/1.0/modules/content/">'
           '<channel><title>Pod</title><description>d</description>'
           '<item><title>Episode 1</title><link>https://example.com/e1</link>'
           '<description>short teaser</description>'
           '<content:encoded><![CDATA[<p>FULL BODY TEXT here</p>]]>'
           '</content:encoded><category>Tech</category>'
           '<category>India</category>'
           '<enclosure url="https://example.com/e1.mp3" '
           'type="audio/mpeg" length="123"/></item></channel></rss>')
    out = _serve(monkeypatch, "https://example.com/feed.xml",
                 "application/rss+xml", rss.encode())
    entry = out["entries"][0]
    assert entry["summary"] == "short teaser"
    assert "FULL BODY TEXT" in entry["content"]
    assert entry["categories"] == ["Tech", "India"]
    assert entry["attachments"] == [
        {"url": "https://example.com/e1.mp3", "type": "audio/mpeg"}]


def test_atom_published_wins_over_updated_and_enclosure(monkeypatch):
    atom = ('<feed xmlns="http://www.w3.org/2005/Atom"><title>F</title>'
            '<entry><title>E</title><link href="https://example.com/e"/>'
            '<link rel="enclosure" type="audio/mpeg" '
            'href="https://example.com/e.mp3"/>'
            '<updated>2026-01-02T00:00:00Z</updated>'
            '<published>2026-01-01T00:00:00Z</published>'
            '<category term="Gardens"/><summary>teaser</summary>'
            '<content>full content body</content></entry></feed>')
    out = _serve(monkeypatch, "https://example.com/atom.xml",
                 "application/atom+xml", atom.encode())
    entry = out["entries"][0]
    assert entry["published"].startswith("2026-01-01")
    assert entry["updated"].startswith("2026-01-02")
    assert entry["summary"] == "teaser"
    assert entry["content"] == "full content body"
    assert entry["categories"] == ["Gardens"]
    assert entry["attachments"][0]["url"] == "https://example.com/e.mp3"


def test_sitemap_and_opml_documents(monkeypatch):
    sitemap = ('<?xml version="1.0"?>'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
               '<url><loc>https://example.com/a</loc>'
               '<lastmod>2026-01-01</lastmod></url>'
               '<url><loc>https://example.com/b</loc></url></urlset>')
    out = _serve(monkeypatch, "https://example.com/sitemap.xml",
                 "application/xml", sitemap.encode())
    assert out["kind"] == "sitemap"
    assert [e["url"] for e in out["entries"]] == [
        "https://example.com/a", "https://example.com/b"]
    assert out["entries"][0]["published"] == "2026-01-01"
    opml = ('<?xml version="1.0"?><opml version="2.0"><head>'
            '<title>My feeds</title></head><body>'
            '<outline text="Gardens" xmlUrl="https://example.com/feed.xml" '
            'htmlUrl="https://example.com/"/></body></opml>')
    out = _serve(monkeypatch, "https://example.com/feeds.opml",
                 "text/x-opml", opml.encode())
    assert out["title"] == "My feeds"
    assert out["entries"][0]["url"] == "https://example.com/feed.xml"


def test_markdown_document_url(monkeypatch):
    md = ("# Garden Notes\n\nRain and [pots](https://example.com/pots) "
          "for the monsoon.\n\n## Herbs\n\n![Basil](/basil.jpg)\n")
    out = _serve(monkeypatch, "https://example.com/notes.md",
                 "text/markdown", md.encode())
    assert out["kind"] == "markdown"
    assert out["title"] == "Garden Notes"
    assert [h["text"] for h in out["headings"]] == ["Garden Notes", "Herbs"]
    assert out["links"][0]["url"] == "https://example.com/pots"
    assert out["images"][0]["url"] == "https://example.com/basil.jpg"


def test_csv_bom_and_leading_comments(monkeypatch):
    body = "﻿# exported from the stall app\nname,qty\napple,3\n"
    out = _serve(monkeypatch, "https://example.com/x.csv",
                 "text/csv", body.encode("utf-8"))
    table = out["tables"][0]
    assert table["headers"] == ["name", "qty"]
    assert table["rows"] == [["apple", "3"]]
    assert any("comment" in w.lower() for w in out["warnings"])


def _one_text_page_pdf(text: str) -> bytes:
    stream = f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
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
            f">>\nstartxref\n{xref}\n%%EOF").encode()
    return bytes(out)


def test_pdf_blank_pages_outline_and_metadata_are_honest(monkeypatch):
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(io.BytesIO(
        _one_text_page_pdf("Monsoon gardens drink rain")))
    writer = PdfWriter()
    page = writer.add_page(reader.pages[0])
    writer.add_blank_page(width=612, height=792)
    writer.add_metadata({"/Title": "Mixed Notes", "/Author": "Meera",
                         "/Keywords": "garden, monsoon",
                         "/Subject": "Season notes"})
    writer.add_outline_item("Chapter One", page)
    buffer = io.BytesIO()
    writer.write(buffer)
    out = _serve(monkeypatch, "https://example.com/mixed.pdf",
                 "application/pdf", buffer.getvalue())
    assert any("1 of 2" in w and "no readable text" in w
               for w in out["warnings"])
    assert out["metadata"]["keywords"] == ["garden", "monsoon"]
    assert out["metadata"]["description"] == "Season notes"
    assert "Chapter One" in [h["text"] for h in out["headings"]]
