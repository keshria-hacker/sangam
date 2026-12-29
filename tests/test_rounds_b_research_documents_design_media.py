"""Round S lane B (research/documents/design/media/slides).

Defects reproduced at base bfd5614a4 (export probes + code
reading; browser journey in the lane report):

1. Document exports vs the in-app preview: strikethrough,
   setext headings, ~~~ fences, tables without outer pipes,
   autolinks, reference links, link titles, escaped markers and
   heading closing hashes leaked as raw Markdown or flattened;
   nested list levels and blockquotes were silently flattened;
   HTML lists were bare <li> with no list around them; plain
   formats dropped every link address (a research report as
   text lost its sources) and a picture with no alt text
   vanished. Word/HTML dropped horizontal rules.
2. Slides -> Word silently dropped a slide's second heading,
   code blocks and quotes (RQ-D fixed the other formats).
   A deck exported as Word/text/HTML dropped its shapes with
   no note; an over-long markdown table was silently cut in
   the handout conversion (and could crash it raw).
3. Media gallery cards named only the kind: two jobs were
   indistinguishable, approval was blind, and a long transcript
   ended mid-sentence with no sign it was cut and no way to
   read the rest. Approve/Cancel could race each other.
4. Research plan: reopening a plan already edited/skipped/noted
   read as dirty untouched ("Approve with changes", discard
   prompt); Source focus / screenshot tick changed after the
   plan appeared were silently ignored on approve.
5. Design download was the bare index.html: a design split
   into style.css/app.js/pictures opened broken from disk.
   Local video/audio/poster/srcset/icon/preload/@import assets
   also stayed relative in the packed one-file form.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["TEST_MODE"] = "1"

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FE = ROOT / "mainfiles" / "frontend" / "js"

_DOC = (
    "Quarterly Report\n"
    "================\n\n"
    "Price ~~500~~ now 400. See [the guide][g1] and "
    "<https://example.com/page> and "
    "[ledger](https://example.org/ledger \"Ledger title\"). "
    "Cost \\*not italic\\*.\n\n"
    "## Marks ##\n\n"
    "Name | Score\n"
    "--- | ---\n"
    "Asha | 90\n\n"
    "- Top point\n"
    "  - Child point\n"
    "    - Grandchild point\n"
    "1. First step\n"
    "   1. Sub step\n\n"
    "> Wise words here\n\n"
    "~~~python\n"
    "total = 42\n"
    "~~~\n\n"
    "---\n\n"
    "![Flow chart](https://example.com/flow.png) and "
    "![](https://example.com/empty.png)\n\n"
    "[g1]: https://example.com/guide \"Guide title\"\n"
)


def _zip_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return " ".join(
            zf.read(name).decode("utf-8", "ignore")
            for name in zf.namelist() if name.endswith(".xml"))


# ---------------------------------------------------------- documents
def test_plain_export_keeps_what_the_preview_shows():
    from backend.document_export import export_document

    txt = export_document("Report", _DOC, "document", "txt") \
        .data.decode()
    assert "Quarterly Report" in txt and "================" not in txt
    assert "Price 500 now 400" in txt and "~~" not in txt
    # Link addresses ride beside their labels in plain formats.
    assert "the guide (https://example.com/guide)" in txt
    assert "[g1]" not in txt and "Guide title" not in txt
    assert "https://example.com/page" in txt
    assert "<https://" not in txt
    assert "ledger (https://example.org/ledger)" in txt
    assert "*not italic*" in txt and "\\*" not in txt
    assert "Marks" in txt and "##" not in txt
    assert "Name  Score" in txt and "Asha  90" in txt
    assert "- Top point" in txt
    assert "  - Child point" in txt
    assert "    - Grandchild point" in txt
    assert "1. First step" in txt and "  1. Sub step" in txt
    assert "> Wise words here" in txt
    assert "total = 42" in txt and "~~~" not in txt
    assert "Flow chart (image: https://example.com/flow.png)" in txt
    assert "(image: https://example.com/empty.png)" in txt


def test_html_export_structure_is_real():
    from backend.document_export import export_document

    html = export_document("Report", _DOC, "document", "html") \
        .data.decode()
    assert "<h1" in html and "Quarterly Report" in html
    assert "<del>500</del>" in html
    assert 'href="https://example.com/guide"' in html
    assert 'href="https://example.org/ledger"' in html
    assert 'href="https://example.com/page"' in html
    assert "<em>not italic</em>" not in html
    assert "*not italic*" in html
    assert "<table>" in html and "<td>Asha</td>" in html
    # Nested lists are nested, inside a real list element.
    assert "<ul><li>Top point<ul><li>Child point" in html
    assert "<ol><li value=\"1\">First step<ol>" in html
    assert "<blockquote><p>Wise words here</p></blockquote>" in html
    assert "<pre>total = 42</pre>" in html
    assert "<hr>" in html
    # Round U-B: a picture is shown, not linked to itself; empty
    # alt still names it, on the image itself.
    assert '<img src="https://example.com/flow.png" alt="Flow chart"' in html
    assert '<img src="https://example.com/empty.png" alt="Image"' in html


def test_word_and_odt_exports_keep_levels_quote_and_strike():
    from backend.document_export import export_document

    docx = export_document("Report", _DOC, "document", "docx")
    from docx import Document
    doc = Document(io.BytesIO(docx.data))
    styles = {p.text: p.style.name for p in doc.paragraphs if p.text}
    assert styles["Top point"] == "List Bullet"
    assert styles["Child point"] == "List Bullet 2"
    assert styles["Grandchild point"] == "List Bullet 3"
    assert styles["Sub step"] == "List Number 2"
    assert styles["Wise words here"] == "Quote"
    struck = [run.text for p in doc.paragraphs for run in p.runs
              if run.font.strike]
    assert struck == ["500"]
    assert "Quarterly Report" in styles
    assert doc.tables and doc.tables[0].rows[1].cells[0].text == "Asha"

    odt = _zip_text(export_document("Report", _DOC, "document",
                                    "odt").data)
    assert "T-strike" in odt and "500" in odt
    assert odt.count("<text:list") >= 3  # nested, not flattened
    assert 'text:style-name="P-quote"' in odt
    assert 'xlink:href="https://example.com/guide"' in odt


def test_unsafe_link_keeps_only_its_label_everywhere():
    from backend.document_export import export_document

    content = "Click [here](javascript:alert(1)) now."
    for fmt in ("txt", "html"):
        out = export_document("T", content, "document", fmt) \
            .data.decode()
        assert "here" in out and "javascript:" not in out


def test_relative_link_keeps_its_target_in_rich_formats():
    from backend.document_export import export_document

    html = export_document(
        "T", "See [the page](docs/page.html) and [top](#part-1).",
        "document", "html").data.decode()
    assert 'href="docs/page.html"' in html
    assert 'href="#part-1"' in html


# ------------------------------------------------------------- slides
_SLIDES = (
    "# First\n\n## Sub heading kept\n\n- point one\n"
    "  - child point\n\n```python\nsecret_code_line = 42\n```\n\n"
    "> a quoted line\n\n---\n\n# Second\n\n- point two"
)


def test_slides_word_export_keeps_heading_code_and_quote(real_pil):
    from backend.document_export import export_document

    for fmt in ("docx", "odt", "txt", "html", "pptx", "odp"):
        result = export_document("Deck", _SLIDES, "slides", fmt)
        text = _zip_text(result.data) if fmt in (
            "docx", "odt", "pptx", "odp") else result.data.decode()
        assert "Sub heading kept" in text, fmt
        assert "secret_code_line" in text, fmt
        assert "a quoted line" in text, fmt
        assert "child point" in text, fmt


def test_slides_powerpoint_keeps_nesting_level(real_pil):
    from backend.document_export import export_document
    from pptx import Presentation

    prs = Presentation(io.BytesIO(
        export_document("Deck", _SLIDES, "slides", "pptx").data))
    levels = {}
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    if para.text:
                        levels[para.text] = para.level
    assert levels["point one"] == 0
    assert levels["child point"] == 1


def test_deck_shape_drop_is_named_in_plain_formats(real_pil):
    from backend.document_export import export_document
    from backend.slide_deck import layout_blocks

    deck = {"sangam_slides": 1, "theme": "paper", "slides": [{
        "id": "s1", "layout": "section", "notes": "",
        "blocks": layout_blocks("section", "Big title")}]}
    content = json.dumps(deck)
    for fmt in ("docx", "txt", "html", "md"):
        result = export_document("Deck", content, "slides", fmt)
        assert "shapes" in result.note, fmt
        assert "PowerPoint" in result.note, fmt
    # The positioned formats keep the shape and say nothing.
    assert export_document("Deck", content, "slides",
                           "pptx").note == ""


def test_markdown_deck_conversion_keeps_words_as_themselves():
    from backend.slide_deck import deck_to_markdown, markdown_to_deck

    deck = markdown_to_deck(
        "# Title\n\n## Second heading\n\n- top\n  - child\n\n"
        "```python\ncode_line = 1\n```\n\n> quoted words\n\n"
        "Name | Score\n--- | ---\nAsha | 90\n")
    slide = deck["slides"][0]
    text = "\n".join(b.get("text", "") for b in slide["blocks"]
                     if b["kind"] == "text")
    assert "Second heading" in text and "##" not in text
    assert "code_line = 1" in text and "```" not in text
    assert "quoted words" in text and "> quoted" not in text
    assert "  • child" in text
    tables = [b for b in slide["blocks"] if b["kind"] == "table"]
    assert tables and tables[0]["rows"][1] == ["Asha", "90"]
    # And back: the child point stays a child in Markdown.
    assert "  - child" in deck_to_markdown(deck)


def test_overlong_slide_table_is_a_plain_refusal_not_a_cut(real_pil):
    from backend.document_export import (
        DocumentExportError,
        export_document,
    )

    rows = "\n".join(f"| Row {i} | {i} |" for i in range(20))
    content = f"# Data\n\n| Name | Value |\n| --- | --- |\n{rows}\n"
    with pytest.raises(DocumentExportError, match="at most 12 rows"):
        export_document("Deck", content, "slides", "handout")
    # PowerPoint still carries every row.
    pptx = _zip_text(export_document("Deck", content, "slides",
                                     "pptx").data)
    assert "Row 19" in pptx


# -------------------------------------------------------------- media
def test_media_list_names_the_job_and_says_when_text_is_cut():
    from backend.api_routes.media_jobs_routes import list_media_jobs
    from backend.models import MediaJob
    from sqlalchemy.ext.asyncio import (
        async_sessionmaker,
        create_async_engine,
    )

    async def run():
        import backend.models  # noqa: F401
        from backend.database import Base
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as db:
            db.add(MediaJob(
                id="m1", user_id="u1", kind="transcribe",
                status="succeeded",
                input_json=json.dumps({"media_id": "mj-x"}),
                result_json=json.dumps({"text": "word " * 200})))
            db.add(MediaJob(
                id="m2", user_id="u1", kind="image",
                status="awaiting_approval",
                input_json=json.dumps(
                    {"prompt": "a marigold garden at dawn"}),
                result_json="{}"))
            db.add(MediaJob(
                id="m3", user_id="u1", kind="image", status="failed",
                error="no engine", input_json="{corrupt",
                result_json="{}"))
            await db.commit()
        async with maker() as db:
            out = await list_media_jobs(
                limit=100, db=db, user=SimpleNamespace(id="u1"))
        return {j["id"]: j for j in out["jobs"]}

    jobs = asyncio.run(run())
    assert jobs["m2"]["title"] == "a marigold garden at dawn"
    assert jobs["m1"]["result"]["text_truncated"] is True
    assert jobs["m1"]["result"]["text_length"] == 1000
    assert len(jobs["m1"]["result"]["text"]) == 301
    assert jobs["m3"]["title"] == ""  # corrupt input degrades plainly


def test_media_gallery_frontend_names_jobs_and_offers_full_text():
    media = (FE / "features/media/media.js").read_text(encoding="utf-8")
    assert "j.title" in media
    assert "See the full text" in media
    assert "text_truncated" in media
    assert "lockCard" in media  # approve/cancel cannot race
    studio = (FE / "features/media/studio.js").read_text(encoding="utf-8")
    assert "j.title" in studio


# ----------------------------------------------------------- research
def test_research_plan_dirty_means_changed_since_loaded():
    research = (FE / "features/knowledge/research.js") \
        .read_text(encoding="utf-8")
    assert "initial:" in research
    assert "rowChanged" in research
    # The stale captured focus/pixel pair is gone; approve reads
    # the controls as they stand.
    assert "planFocus" not in research
    assert "planPixel" not in research


# ------------------------------------------------------------- design
def test_design_download_packs_local_assets():
    studio = (FE / "features/design/design-studio.js") \
        .read_text(encoding="utf-8")
    assert "preview=1&inline_assets=1" in studio
    assert "packed into it" in studio


def test_design_preview_packs_media_srcset_icon_and_imports(tmp_path):
    from backend import design_preview

    project = tmp_path / "project"
    project.mkdir()
    (project / "clip.mp4").write_bytes(b"video-bytes")
    (project / "poster.png").write_bytes(b"poster-bytes")
    (project / "small.png").write_bytes(b"small")
    (project / "large.png").write_bytes(b"large")
    (project / "icon.png").write_bytes(b"icon")
    (project / "font.woff2").write_bytes(b"font")
    (project / "base.css").write_text("h1 { color: maroon }", encoding="utf-8")
    (project / "theme.css").write_text(
        '@import "base.css" screen;\np { color: ink }', encoding="utf-8")
    (project / "app.js").write_text("document.title = 'Hi';", encoding="utf-8")
    entry = project / "index.html"
    entry.write_text(
        '<link rel="stylesheet" href="theme.css">'
        '<link rel="icon" href="icon.png">'
        '<link rel="preload" as="font" href="font.woff2">'
        '<video src="clip.mp4" poster="poster.png"></video>'
        '<img src="small.png" srcset="small.png 1x, large.png 2x">'
        '<picture><source srcset="large.png"></picture>'
        '<script type="module" src="app.js"></script>',
        encoding="utf-8")

    packed = design_preview.prepare_design_preview(
        entry, project, inline=True)
    assert packed is not None
    assert "data:video/mp4;base64," in packed
    assert 'poster="data:image/png;base64,' in packed
    # The data URL comma is percent-encoded so it survives
    # srcset candidate splitting.
    assert "srcset=\"data:image/png;base64%2C" in packed
    assert 'rel="icon" href="data:image/png;base64,' in packed
    assert 'as="font" href="data:font/woff2;base64,' in packed
    # @import string form packed, media query kept.
    assert "maroon" in packed or "data:text/css;base64," in packed
    assert "screen" in packed
    # A module packs only in the one-file form; the served
    # preview keeps it relative so its imports still resolve.
    assert 'type="module" src="data:text/javascript;base64,' in packed
    served = design_preview.prepare_design_preview(entry, project)
    assert served is not None
    assert '<script type="module" src="app.js"></script>' in served
    # Nothing local is left pointing at a file that stays behind.
    for leftover in ('src="clip.mp4"', 'poster="poster.png"',
                     'href="icon.png"', 'href="font.woff2"'):
        assert leftover not in packed
