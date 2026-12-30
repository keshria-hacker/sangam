"""Round U lane B: pictures and deep headings survive export.

Reproduced in real Chromium (desktop + 390px, isolated data/mock):
the document preview showed three ``<img>`` pictures, but the HTML
export contained no image at all — web pictures became links to
themselves and an embedded ``data:`` picture became just its alt
word, with no export note. A long embedded picture leaked its raw
Markdown (base64) into HTML. Headings 4-6 flattened to heading 3.
"""
import io
import zipfile

PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1"
       "HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aK1sAAAAASUVORK5CYII=")
DOC = (
    "# Trip notes\n\n"
    "#### Deep four\n\n"
    "##### Five\n\n"
    "###### Six\n\n"
    f"![Pixel]({PNG})\n\n"
    "Text ![inline dog](https://example.com/dog.jpg) more.\n\n"
    "![](https://example.com/empty.png)\n"
)


def test_html_export_shows_pictures_not_links_to_them():
    from backend.document_export import export_document

    html = export_document("Trip", DOC, "document", "html").data.decode()
    assert f'<img src="{PNG}" alt="Pixel"' in html
    assert '<img src="https://example.com/dog.jpg" alt="inline dog"' in html
    # Empty alt still names the picture, now on the image itself.
    assert '<img src="https://example.com/empty.png" alt="Image"' in html
    assert '<a href="https://example.com/dog.jpg">' not in html


def test_long_embedded_picture_does_not_leak_raw_markdown():
    from backend.document_export import export_document

    big = "data:image/png;base64," + "A" * 5000
    md = f"Before\n\n![Big photo]({big})\n\nAfter\n"
    html = export_document("T", md, "document", "html").data.decode()
    assert f'<img src="{big}" alt="Big photo"' in html
    assert "![Big photo]" not in html
    txt = export_document("T", md, "document", "txt")
    assert "Big photo (embedded image)" in txt.data.decode()
    assert "named in words" in txt.note


def test_word_and_odt_embed_embedded_picture_link_web_picture():
    from backend.document_export import export_document

    docx = export_document("Trip", DOC, "document", "docx")
    from docx import Document
    doc = Document(io.BytesIO(docx.data))
    assert len(doc.inline_shapes) == 1
    with zipfile.ZipFile(io.BytesIO(docx.data)) as zf:
        assert any(name.startswith("word/media/")
                   for name in zf.namelist())
        document_xml = zf.read("word/document.xml").decode()
    # The web picture stays a linked description, never fetched,
    # and the export note says so plainly.
    assert "inline dog" in document_xml
    assert "live on the web were not embedded" in docx.note

    odt = export_document("Trip", DOC, "document", "odt")
    with zipfile.ZipFile(io.BytesIO(odt.data)) as zf:
        assert "Pictures/pic1.png" in zf.namelist()
        content = zf.read("content.xml").decode()
        manifest = zf.read("META-INF/manifest.xml").decode()
    assert '<draw:image xlink:href="Pictures/pic1.png"' in content
    assert "Pictures/pic1.png" in manifest
    assert "live on the web were not embedded" in odt.note


def test_word_only_formats_name_pictures_and_say_so(real_pil):
    from backend.document_export import export_document

    # Round V-A: PDF/PowerPoint/ODP now show the embedded picture
    # (see test_round_v_a_slide_pictures.py); only the word-only
    # formats still name every picture.
    for fmt in ("txt", "csv"):
        result = export_document("Trip", DOC, "document", fmt)
        assert "Pictures are named in words" in result.note, fmt
    for fmt in ("pdf", "pptx", "odp"):
        result = export_document("Trip", DOC, "document", fmt)
        assert "live on the web were not embedded" in result.note, fmt
    txt = export_document("Trip", DOC, "document", "txt").data.decode()
    assert "Pixel (embedded image)" in txt
    assert "inline dog (image: https://example.com/dog.jpg)" in txt
    # Markdown keeps the native syntax and needs no note.
    md = export_document("Trip", DOC, "document", "md")
    assert md.note == "" and f"![Pixel]({PNG})" in md.data.decode()


def test_unsafe_picture_source_keeps_only_its_description():
    from backend.document_export import export_document

    md = ("![Bad](javascript:alert(1))\n\n"
          "![Svg](data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=)\n")
    html = export_document("T", md, "document", "html").data.decode()
    assert "Bad" in html and "Svg" in html
    assert "javascript:" not in html and "<img" not in html
    assert "svg+xml" not in html


def test_deep_headings_keep_their_level_everywhere():
    from backend.document_export import export_document

    html = export_document("Trip", DOC, "document", "html").data.decode()
    assert '<h4 id="part-2">Deep four</h4>' in html
    assert '<h5 id="part-3">Five</h5>' in html
    assert '<h6 id="part-4">Six</h6>' in html

    from docx import Document
    doc = Document(io.BytesIO(
        export_document("Trip", DOC, "document", "docx").data))
    styles = {p.text: p.style.name for p in doc.paragraphs if p.text}
    assert styles["Deep four"] == "Heading 4"
    assert styles["Five"] == "Heading 5"
    assert styles["Six"] == "Heading 6"

    odt = export_document("Trip", DOC, "document", "odt")
    with zipfile.ZipFile(io.BytesIO(odt.data)) as zf:
        content = zf.read("content.xml").decode()
        styles_xml = zf.read("styles.xml").decode()
    assert 'text:outline-level="4"' in content
    assert 'text:outline-level="6"' in content
    assert 'style:name="Heading_20_4"' in styles_xml
    assert 'style:name="Heading_20_6"' in styles_xml


def test_slide_html_shows_picture_link_and_emphasis():
    from backend.document_export import export_document

    md = ("# Slide **one**\n"
          "- point with [link](https://example.com)\n\n"
          "![Cat](https://example.com/cat.png)\n")
    html = export_document("T", md, "slides", "html").data.decode()
    assert "<strong>one</strong>" in html
    assert '<a href="https://example.com">link</a>' in html
    assert '<img src="https://example.com/cat.png" alt="Cat"' in html


def test_deck_picture_survives_word_and_html_export():
    import json

    from backend.document_export import export_document

    deck = {
        "sangam_slides": 1, "theme": "paper",
        "slides": [{
            "blocks": [
                {"kind": "text", "text": "My slide", "x": 5, "y": 5,
                 "w": 90, "h": 15, "size": 32, "bold": True,
                 "align": "left", "color": "#262019"},
                {"kind": "image", "src": PNG, "alt": "Pixel",
                 "x": 5, "y": 25, "w": 40, "h": 40},
            ],
            "notes": "",
        }],
    }
    content = json.dumps(deck)
    html = export_document("Deck", content, "slides", "html") \
        .data.decode()
    assert f'<img src="{PNG}" alt="Pixel"' in html
    assert "[Picture:" not in html
    from docx import Document
    doc = Document(io.BytesIO(
        export_document("Deck", content, "slides", "docx").data))
    assert len(doc.inline_shapes) == 1


def test_export_note_header_is_readable_cross_origin():
    # Desktop serves the frontend and backend from different
    # origins; without CORS exposure the browser hides the
    # X-Sangam-Export-Note header and every export warning
    # (pictures/shapes not in this file) silently vanished.
    from pathlib import Path

    main_py = (Path(__file__).resolve().parents[1]
               / "mainfiles" / "backend" / "main.py").read_text(
                   encoding="utf-8")
    assert '"X-Sangam-Export-Note"' in main_py
