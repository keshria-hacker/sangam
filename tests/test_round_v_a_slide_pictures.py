"""Round V lane A: slide pictures are shown, not just named.

Reproduced first: Markdown slides (and documents) exported to
PowerPoint/OpenDocument/PDF named an embedded picture in words
("Red block (embedded image)") with no picture in the file, even
though all three formats can show it; the handout printed the
raw ``![alt](data:...)`` syntax; a deck GIF/WebP in PDF and a
WebP in PowerPoint were skipped while the note falsely called
them "linked"; a WebP in Word fell back to its alt word with a
"web picture" note; an embedded picture inside a quote became a
linked description in ODT; speaker-notes Markdown leaked raw.
Verified by unzipping the outputs and rendering them with
LibreOffice/pdftoppm (red/blue/green blocks on the pages).
"""
import base64
import io
import json
import struct
import zipfile
import zlib


def _png(w, h, rgb):
    def chunk(kind, data):
        body = kind + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    data = (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2,
                                         0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(data).decode()


RED = _png(80, 40, (255, 0, 0))
BLUE = _png(40, 80, (0, 0, 255))
GIF = ("data:image/gif;base64,"
       "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
WEBP = ("data:image/webp;base64,"
        "UklGRiQAAABXRUJQVlA4IBgAAAAwAQCdASoBAAEAAwA0JaQAA3AA/vuUAAA=")
SLIDES = (
    "# Trip\n- point one\n- point two\n\n"
    f"![Red block]({RED})\n\n"
    "![Web cat](https://example.com/cat.png)\n"
    "---\n# Second\n"
    f"- ![Blue block]({BLUE}) inline point\n")


def _members(data):
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return {name: zf.read(name) for name in zf.namelist()}


def _extract(tmp_path, data, ext):
    from backend.document import extract_text

    path = tmp_path / f"out.{ext}"
    path.write_bytes(data)
    return extract_text(path, ext)


def test_pptx_slides_show_embedded_pictures(tmp_path, real_pil):
    from backend.document_export import export_document
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    out = export_document("Trip", SLIDES, "slides", "pptx")
    members = _members(out.data)
    assert len([n for n in members
                if n.startswith("ppt/media/")]) == 2
    prs = Presentation(io.BytesIO(out.data))
    pictures = [shape for slide in prs.slides
                for shape in slide.shapes
                if shape.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(pictures) == 2
    # Alt text rides on the picture; points keep their words and
    # a real width (setting height alone wrote a zero width and
    # the bullets vanished in LibreOffice).
    assert {p._element.nvPicPr.cNvPr.get("descr")
            for p in pictures} == {"Red block", "Blue block"}
    body = prs.slides[0].placeholders[1]
    assert body.width.inches > 8
    assert "point one" in body.text_frame.text
    # The web picture is named in words, never fetched, and the
    # note says exactly that.
    assert "Web cat (image: https://example.com/cat.png)" \
        in body.text_frame.text
    assert "live on the web were not embedded" in out.note
    assert "named in words in this format" not in out.note
    text = _extract(tmp_path, out.data, "pptx")
    assert "point one" in text and "inline point" in text


def test_odp_slides_show_embedded_pictures(tmp_path):
    from backend.document_export import export_document

    out = export_document("Trip", SLIDES, "slides", "odp")
    members = _members(out.data)
    pictures = [n for n in members if n.startswith("Pictures/")]
    assert len(pictures) == 2
    content = members["content.xml"].decode()
    assert content.count("<draw:image") == 2
    assert "<svg:title>Red block</svg:title>" in content
    assert "Web cat (image: https://example.com/cat.png)" in content
    assert "live on the web were not embedded" in out.note
    manifest = members["META-INF/manifest.xml"].decode()
    assert all(name in manifest for name in pictures)
    assert "point one" in _extract(tmp_path, out.data, "odp")


def test_pdf_slides_and_document_show_embedded_pictures(tmp_path, real_pil):
    from backend.document_export import export_document

    out = export_document("Trip", SLIDES, "slides", "pdf")
    assert out.data.count(b"/Subtype /Image") == 2
    text = _extract(tmp_path, out.data, "pdf")
    assert "point one" in text
    # The caption keeps the picture's words readable.
    assert "Red block" in text and "Blue block" in text
    assert "Web cat (image: https://example.com/cat.png)" in text
    assert "live on the web were not embedded" in out.note

    doc = f"# Doc\n\nBefore.\n\n![Red block]({RED})\n\nAfter.\n"
    out = export_document("Doc", doc, "document", "pdf")
    assert b"/Subtype /Image" in out.data
    assert out.note == ""
    assert "Red block" in _extract(tmp_path, out.data, "pdf")
    # A document exported as slides shows its picture too.
    for fmt in ("pptx", "odp"):
        out = export_document("Doc", doc, "document", fmt)
        members = _members(out.data)
        assert any("media" in n or n.startswith("Pictures/")
                   for n in members), fmt
        assert out.note == "", fmt


def test_picture_only_slide_and_many_pictures(real_pil):
    from backend.document_export import export_document
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    md = "# Only\n\n" + "\n\n".join(
        f"![P{i}]({_png(30, 30, (i * 40, 0, 0))})" for i in range(4))
    out = export_document("Only", md, "slides", "pptx")
    prs = Presentation(io.BytesIO(out.data))
    pictures = [shape for shape in prs.slides[0].shapes
                if shape.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(pictures) == 4
    for picture in pictures:  # every picture stays on the slide
        assert picture.left.inches >= 0
        assert picture.left.inches + picture.width.inches <= 10.01
        assert picture.top.inches >= 0
        assert picture.top.inches + picture.height.inches <= 7.51
    assert out.note == ""


def test_code_block_picture_syntax_stays_code():
    from backend.document_export import export_document

    md = f"# Code\n\n```\n![Red block]({RED})\n```\n"
    for fmt in ("pptx", "odp", "pdf"):
        out = export_document("Code", md, "slides", fmt)
        if fmt == "pdf":
            assert b"/Subtype /Image" not in out.data
        else:
            members = _members(out.data)
            assert not any("media" in n
                           or n.startswith("Pictures/")
                           for n in members), fmt
        assert out.note == "", fmt


def _deck(src, alt="Pic"):
    return json.dumps({
        "sangam_slides": 1, "theme": "paper",
        "slides": [{"blocks": [
            {"kind": "text", "text": "S", "x": 5, "y": 5, "w": 90,
             "h": 15, "size": 32, "bold": True, "align": "left",
             "color": "#262019"},
            {"kind": "image", "src": src, "alt": alt, "x": 5,
             "y": 25, "w": 40, "h": 40}], "notes": ""}]})


def test_deck_gif_webp_show_in_pdf_handout_and_pptx(real_pil):
    from backend.document_export import export_document

    for src in (GIF, WEBP):
        for fmt in ("pdf", "handout"):
            out = export_document("T", _deck(src), "slides", fmt)
            assert b"/Subtype /Image" in out.data, (src[:20], fmt)
            assert "linked" not in out.note
            assert out.note == "", (src[:20], fmt, out.note)
        out = export_document("T", _deck(src), "slides", "pptx")
        members = _members(out.data)
        assert any(n.startswith("ppt/media/") for n in members)
        assert out.note == ""


def test_animated_gif_pdf_says_still_first_frame(real_pil):
    from backend.document_export import export_document
    from PIL import Image

    buf = io.BytesIO()
    frame1 = Image.new("RGB", (10, 10), (255, 0, 0))
    frame2 = Image.new("RGB", (10, 10), (0, 0, 255))
    frame1.save(buf, format="GIF", save_all=True,
                append_images=[frame2], duration=100, loop=0)
    src = ("data:image/gif;base64,"
           + base64.b64encode(buf.getvalue()).decode())
    out = export_document("T", _deck(src), "slides", "pdf")
    assert b"/Subtype /Image" in out.data
    assert "still first frame" in out.note


def test_web_picture_named_in_place_in_deck_exports(tmp_path):
    from backend.document_export import export_document

    deck = _deck("https://example.com/cat.png", alt="Web cat")
    for fmt in ("pptx", "odp", "pdf", "handout"):
        out = export_document("T", deck, "slides", fmt)
        assert "live on the web were not embedded" in out.note, fmt
        text = _extract(tmp_path, out.data,
                        "pdf" if fmt == "handout" else fmt)
        assert "Web cat" in text, fmt


def test_handout_from_markdown_shows_picture_not_raw_syntax(tmp_path):
    from backend.document_export import export_document

    out = export_document("Trip", SLIDES, "slides", "handout")
    assert b"/Subtype /Image" in out.data
    assert b"data:image" not in out.data
    assert "live on the web were not embedded" in out.note
    text = _extract(tmp_path, out.data, "pdf")
    assert "point one" in text and "Web cat" in text
    # Bullets are bullets, not "?" (WinAnsi, not latin-1).
    assert "• point one" in text
    assert "? point" not in text


def test_markdown_to_deck_picture_block_roundtrip():
    from backend.slide_deck import deck_to_markdown, markdown_to_deck

    deck = markdown_to_deck(SLIDES)
    images = [block for slide in deck["slides"]
              for block in slide["blocks"]
              if block["kind"] == "image"]
    assert [b["alt"] for b in images] == \
        ["Red block", "Web cat", "Blue block"]
    assert images[0]["src"] == RED
    back = deck_to_markdown(deck)
    assert f"![Red block]({RED})" in back
    assert "point one" in back and "inline point" in back
    # Code-fence picture syntax stays a literal code point.
    deck = markdown_to_deck(f"# C\n\n```\n![Red]({RED})\n```\n")
    assert not any(block["kind"] == "image"
                   for slide in deck["slides"]
                   for block in slide["blocks"])


def test_speaker_notes_picture_named_not_raw():
    from backend.document_export import export_document
    from pptx import Presentation

    md = (f"# S\n- point\n\n> Speaker notes: show ![Red]({RED}) "
          "and [guide](https://example.com)\n")
    out = export_document("S", md, "slides", "pptx")
    prs = Presentation(io.BytesIO(out.data))
    notes = prs.slides[0].notes_slide.notes_text_frame.text
    assert "data:image" not in notes and "![" not in notes
    assert "Red (embedded image)" in notes
    assert "guide (https://example.com)" in notes
    handout = export_document("S", md, "slides", "handout")
    assert b"data:image" not in handout.data


def test_webp_word_and_quote_picture_odt(real_pil):
    from backend.document_export import export_document
    from docx import Document

    doc = f"# Doc\n\n![Webby]({WEBP})\n"
    out = export_document("Doc", doc, "document", "docx")
    assert len(Document(io.BytesIO(out.data)).inline_shapes) == 1
    assert out.note == ""
    # An embedded picture inside a quote embeds in ODT too (it
    # became a linked description before).
    quoted = f"# Doc\n\n> ![Red block]({RED}) quoted words\n"
    out = export_document("Doc", quoted, "document", "odt")
    members = _members(out.data)
    assert "Pictures/pic1.png" in members
    assert out.note == ""


def test_damaged_picture_named_and_counted_everywhere():
    from backend.document_export import export_document

    bad = "data:image/png;base64," + base64.b64encode(
        b"not a png at all").decode()
    md = f"# S\n- point\n\n![Broken]({bad})\n"
    for fmt in ("pptx", "odp", "pdf", "docx", "odt"):
        out = export_document("S", md, "slides", fmt)
        assert "could not be shown" in out.note, (fmt, out.note)
        assert "live on the web" not in out.note, fmt
        if fmt in ("pptx", "odp", "docx", "odt"):
            members = _members(out.data)
            assert not any("media" in n
                           or n.startswith("Pictures/")
                           for n in members), fmt
        if fmt == "pdf":
            assert b"/Subtype /Image" not in out.data


def test_hindi_words_and_picture_in_pdf(tmp_path):
    from backend.document_export import export_document

    md = f"# यात्रा\n- पहला बिंदु\n\n![लाल]({RED})\n"
    out = export_document("यात्रा", md, "slides", "pdf")
    assert b"/Subtype /Image" in out.data
    text = _extract(tmp_path, out.data, "pdf")
    assert "पहला" in text and "लाल" in text


def test_slide_editor_converts_markdown_pictures_to_blocks():
    # The editor's own Markdown conversion (slide_editor.js) is
    # what a customer actually opens; it used to leave the raw
    # ![alt](data:...) syntax as a text point, so exports from
    # the editor printed base64. Verified in real Chromium
    # (desktop + 390px): the picture shows as a block and the
    # PowerPoint/PDF/ODP downloads contain it. This pin keeps
    # the conversion from regressing to text points.
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "mainfiles"
              / "frontend" / "js" / "features" / "create"
              / "slide_editor.js").read_text(encoding="utf-8")
    assert "MD_PICTURE" in source
    assert "kind: 'image'" in source
    assert "takePictures" in source
    assert "Speaker notes:" in source
