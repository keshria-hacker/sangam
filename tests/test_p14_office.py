"""P14-OFFICE: slides table block + picture crop, document footnotes.

Provider-free, no AI: a table is a deck block like text/picture/shape,
crop is fractions of the picture, and footnotes are the Markdown
``[^label]`` syntax the preview already renders — now exported honestly
(real Word footnotes, linked HTML notes, numbered PDF/text notes).
"""
from __future__ import annotations

import io
import json
import os
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402


def _png_data_uri() -> str:
    # A real 2x2 RGB PNG (the PDF exporter decodes PNG itself, so the
    # fixture must be a format it honestly embeds).
    import base64
    import struct
    import zlib

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    raw = b"\x00\xff\x00\x00\x00\xff\x00" b"\x00\x00\x00\xff\xff\xff\xff"
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw))
           + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode()


def _deck(blocks) -> str:
    return json.dumps({"sangam_slides": 1, "theme": "paper", "slides": [
        {"id": "s1", "layout": "blank", "notes": "", "blocks": blocks}]})


def _table_block(**over):
    block = {"id": "t1", "kind": "table", "x": 6, "y": 24, "w": 88, "h": 50,
             "rows": [["Item", "Price"], ["Tea", "Rs 20"], ["Coffee", "Rs 40"]]}
    block.update(over)
    return block


# ------------------------------------------------------------ table block
def test_table_block_parse_normalise_and_reject():
    from backend.slide_deck import SlideDeckError, parse_deck

    deck = parse_deck(_deck([_table_block()]))
    table = deck["slides"][0]["blocks"][0]
    assert table["kind"] == "table"
    assert table["rows"][0] == ["Item", "Price"]
    assert table["header"] is True and table["size"] == 18
    # Ragged rows are padded to one honest rectangle.
    ragged = parse_deck(_deck([_table_block(
        rows=[["A", "B", "C"], ["only"]])]))["slides"][0]["blocks"][0]
    assert ragged["rows"] == [["A", "B", "C"], ["only", "", ""]]
    # Numbers from an agent become text, not a refusal.
    nums = parse_deck(_deck([_table_block(
        rows=[["N", 5]])]))["slides"][0]["blocks"][0]
    assert nums["rows"] == [["N", "5"]]
    for bad in (
        _table_block(rows=[]),
        _table_block(rows=[["x"]] * 13),
        _table_block(rows=[["x"] * 9]),
        _table_block(rows=[["x" * 201]]),
        _table_block(rows="not rows"),
        _table_block(rows=[["ok"], "not a row"]),
    ):
        with pytest.raises(SlideDeckError):
            parse_deck(_deck([bad]))


def test_table_markdown_round_trip():
    from backend.slide_deck import deck_to_markdown, markdown_to_deck, parse_deck

    deck = parse_deck(_deck([
        {"id": "b1", "kind": "text", "x": 6, "y": 6, "w": 88, "h": 14,
         "text": "Prices", "size": 32, "bold": True},
        _table_block(rows=[["Item", "Note"], ["Tea | hot", "line1\nline2"]]),
    ]))
    md = deck_to_markdown(deck)
    assert "| Item | Note |" in md and "| --- | --- |" in md
    assert "Tea \\| hot" in md  # a pipe in a cell cannot break the table
    back = markdown_to_deck(md)
    tables = [b for s in back["slides"] for b in s["blocks"]
              if b["kind"] == "table"]
    assert len(tables) == 1
    assert tables[0]["rows"][0] == ["Item", "Note"]
    assert tables[0]["rows"][1][0] == "Tea | hot"


def test_table_pptx_native_and_pdf_drawn():
    from backend.document_export import export_document

    content = _deck([_table_block()])
    pptx = export_document("Prices", content, "slides", "pptx")
    from pptx import Presentation
    prs = Presentation(io.BytesIO(pptx.data))
    tables = [s.table for s in prs.slides[0].shapes if s.has_table]
    assert len(tables) == 1
    assert tables[0].cell(0, 0).text == "Item"
    assert tables[0].cell(2, 1).text == "Rs 40"
    pdf = export_document("Prices", content, "slides", "pdf")
    assert b"(Item)" in pdf.data and b"(Coffee)" in pdf.data
    handout = export_document("Prices", content, "slides", "handout")
    assert b"(Item)" in handout.data
    # Word/HTML go through the markdown form and keep a real table.
    docx = export_document("Prices", content, "slides", "docx")
    from docx import Document
    doc = Document(io.BytesIO(docx.data))
    assert doc.tables and doc.tables[0].cell(1, 0).text == "Tea"


# ------------------------------------------------------------ picture crop
def test_picture_crop_parse_clamp_and_omit():
    from backend.slide_deck import parse_deck

    def image(crop=None):
        block = {"id": "i1", "kind": "image", "x": 10, "y": 10, "w": 40,
                 "h": 40, "src": _png_data_uri(), "alt": "x"}
        if crop is not None:
            block["crop"] = crop
        return parse_deck(_deck([block]))["slides"][0]["blocks"][0]

    assert "crop" not in image()  # old decks keep their exact shape
    assert "crop" not in image({"l": 0, "t": 0, "r": 0, "b": 0})
    cropped = image({"l": 0.25, "t": 0.1, "r": 0.2, "b": 0})
    assert cropped["crop"] == {"l": 0.25, "t": 0.1, "r": 0.2, "b": 0}
    # Junk is clamped so a visible slice always remains.
    wild = image({"l": 0.99, "t": -1, "r": 0.99, "b": "junk"})
    assert wild["crop"]["l"] + wild["crop"]["r"] < 0.95
    assert wild["crop"]["t"] == 0 and wild["crop"]["b"] == 0


def test_picture_crop_pptx_and_pdf_clip(real_pil, monkeypatch):
    # python-pptx binds PIL.Image at import; the conftest OCR mock may
    # have been bound by an earlier test in this process, so point it
    # at the real Pillow this test asked for.
    import pptx.parts.image as _pptx_image

    monkeypatch.setattr(_pptx_image, "PIL_Image", real_pil)
    from backend.document_export import export_document

    content = _deck([{"id": "i1", "kind": "image", "x": 10, "y": 10,
                      "w": 40, "h": 40, "src": _png_data_uri(), "alt": "x",
                      "crop": {"l": 0.25, "t": 0.1, "r": 0.2, "b": 0.05}}])
    pptx = export_document("Pic", content, "slides", "pptx")
    from pptx import Presentation
    prs = Presentation(io.BytesIO(pptx.data))
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    pics = [s for s in prs.slides[0].shapes
            if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(pics) == 1
    assert abs(pics[0].crop_left - 0.25) < 0.01
    assert abs(pics[0].crop_top - 0.1) < 0.01
    assert abs(pics[0].crop_right - 0.2) < 0.01
    assert abs(pics[0].crop_bottom - 0.05) < 0.01
    pdf = export_document("Pic", content, "slides", "pdf")
    assert b" re W n" in pdf.data  # clipped to the block, image scaled up


# ------------------------------------------------------------ footnotes
_DOC = ("# Report\n\nTea is popular.[^tea] Coffee too.[^coffee] "
        "Tea again.[^tea] Missing stays.[^nope]\n\n"
        "[^coffee]: Coffee note here.\n"
        "[^tea]: Tea note here.\n"
        "[^unused]: Never referenced.\n")


def test_footnote_docx_real_footnotes():
    from backend.document_export import export_document

    result = export_document("Report", _DOC, "doc", "docx")
    with zipfile.ZipFile(io.BytesIO(result.data)) as zf:
        names = zf.namelist()
        assert "word/footnotes.xml" in names
        footnotes = zf.read("word/footnotes.xml").decode()
        document = zf.read("word/document.xml").decode()
    # Numbered by first reference (tea=1, coffee=2), not definition order.
    assert footnotes.index("Tea note here.") < footnotes.index("Coffee note here.")
    assert "Never referenced" not in footnotes
    assert document.count("footnoteReference") == 3
    assert "[^tea]" not in document and "[^nope]" in document


def test_footnote_html_pdf_txt_and_md():
    from backend.document_export import export_document

    html = export_document("Report", _DOC, "doc", "html").data.decode()
    assert '<sup><a href="#fn-1"' in html and 'id="fn-1"' in html
    assert "Tea note here." in html and "Never referenced" not in html
    assert "[^tea]" not in html and "[^nope]" in html
    txt = export_document("Report", _DOC, "doc", "txt").data.decode()
    assert "popular.[1]" in txt and "1. Tea note here." in txt
    assert "2. Coffee note here." in txt and "[^tea]" not in txt
    pdf = export_document("Report", _DOC, "doc", "pdf").data
    # P51B3-B: embedded-font PDF — assert on extracted text, not raw
    # bytes (glyph IDs are not ASCII any more).
    from io import BytesIO

    from pypdf import PdfReader

    pdf_text = "".join(
        page.extract_text() or ""
        for page in PdfReader(BytesIO(pdf)).pages)
    assert "Tea note here." in pdf_text and "[^tea]" not in pdf_text
    # Markdown keeps the native syntax exactly (round-trip).
    md = export_document("Report", _DOC, "doc", "md").data.decode()
    assert "[^tea]: Tea note here." in md


def test_footnote_code_fence_untouched_and_multiline():
    from backend.document_export import export_document

    doc = ("Text.[^a]\n\n```\n[^a]: not a definition\nref [^a] in code\n```\n\n"
           "[^a]: Real note\n    continues here.\n")
    txt = export_document("T", doc, "doc", "txt").data.decode()
    assert "Text.[1]" in txt
    assert "1. Real note continues here." in txt
    assert "[^a]: not a definition" in txt  # code stays code


def test_footnote_in_slides_markdown_pptx():
    from backend.document_export import export_document

    content = "# Talk\n- Point one.[^src]\n\n[^src]: Source note.\n"
    pptx = export_document("Talk", content, "slides", "pptx")
    from pptx import Presentation
    prs = Presentation(io.BytesIO(pptx.data))
    texts = [sh.text for s in prs.slides for sh in s.shapes
             if sh.has_text_frame]
    assert any("Point one.[1]" in t for t in texts)
    assert any("1. Source note." in t for t in texts)


# ------------------------------------------------------------ frontend
def test_frontend_table_and_crop_surface():
    editor = (_ROOT / "mainfiles/frontend/js/features/create/"
              "slide_editor.js").read_text(encoding="utf-8")
    assert 'data-act="add-table"' in editor
    assert "slide-table" in editor
    assert "data-crop" in editor  # crop sliders for a selected picture
    assert "Add row" in editor and "Add column" in editor
    # P51B88-B: surface styles split into surfaces.css (loaded
    # by index.html); pin against both sheets, not style.css only.
    css = ((_ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
           + (_ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8"))
    assert ".slide-table" in css
