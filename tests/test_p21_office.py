"""P21-OFFICE: ODF export (ODT/ODS/ODP) + office depth.

Phase 20 made LibreOffice files open in Sangam; this batch closes the
recorded leftover — Sangam files now also save back as OpenDocument,
stdlib zip/XML only, round-trip tested against Sangam's own importer.
Plus daily-driver depth: inline bold/italic/code/links survive Word,
HTML and ODT export; markdown speaker notes become real speaker
notes; a Hindi title keeps its name in the downloaded file.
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


def _extract(tmp_path, data: bytes, ext: str) -> str:
    from backend.document import extract_text

    path = tmp_path / f"roundtrip.{ext}"
    path.write_bytes(data)
    return extract_text(path, ext)


def _members(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return {info.filename: zf.read(info.filename)
                for info in zf.infolist()}


_DOC = (
    "# Quarterly report\n\n"
    "Sales grew **strongly** this *quarter*, see "
    "[the ledger](https://example.org/ledger) and `code`.\n\n"
    "- First point\n- Second point\n\n"
    "1. Step one\n2. Step two\n\n"
    "| Item | Cost |\n| --- | --- |\n| Pens | 40 |\n| Paper | 120 |\n\n"
    "A claim.[^src]\n\n[^src]: Checked against the register.\n"
)


def test_odt_export_roundtrips_through_own_importer(tmp_path):
    from backend.document_export import export_document

    out = export_document("Quarterly report", _DOC, "doc", "odt")
    assert out.filename == "Quarterly_report.odt"
    assert out.media_type == "application/vnd.oasis.opendocument.text"
    members = _members(out.data)
    # ODF package shape: mimetype first + stored, manifest, meta.
    with zipfile.ZipFile(io.BytesIO(out.data)) as zf:
        first = zf.infolist()[0]
        assert first.filename == "mimetype"
        assert first.compress_type == zipfile.ZIP_STORED
    assert members["mimetype"] == \
        b"application/vnd.oasis.opendocument.text"
    assert "META-INF/manifest.xml" in members
    assert b"Quarterly report" in members["meta.xml"]
    content = members["content.xml"].decode()
    # Real structure, not flattened text: heading, lists, table,
    # footnote, link, bold/italic spans.
    assert 'text:outline-level="1"' in content
    assert "<text:list" in content
    assert "<table:table" in content
    assert 'text:note-class="footnote"' in content
    assert 'xlink:href="https://example.org/ledger"' in content
    assert "strongly" in content and "bold" in content
    text = _extract(tmp_path, out.data, "odt")
    assert "# Quarterly report" in text
    assert "Sales grew strongly this quarter" in text
    assert "- First point" in text
    assert "| Pens | 40 |" in text
    assert "Notes" in text and "Checked against the register." in text
    assert "[^src]" not in text


def test_odt_export_escapes_xml_and_keeps_unicode(tmp_path):
    from backend.document_export import export_document

    out = export_document(
        "रिपोर्ट", "# शीर्षक\n\n5 < 6 & \"quotes\" — ₹500\n", "doc", "odt")
    text = _extract(tmp_path, out.data, "odt")
    assert "शीर्षक" in text and '5 < 6 & "quotes" — ₹500' in text


def _workbook() -> str:
    from backend.spreadsheet import serialize_workbook

    return serialize_workbook({
        "sangam_sheet": 1, "active": 0,
        "sheets": [
            {"name": "Budget", "freeze_rows": 1,
             "col_widths": {"A": 240},
             "cells": {
                 "A1": {"v": "Item"}, "B1": {"v": "Cost"},
                 "A2": {"v": "Pens"}, "B2": {"v": "40"},
                 "A3": {"v": "Paper"}, "B3": {"v": "120.5"},
                 "A4": {"v": "Total"}, "B4": {"v": "=SUM(B2:B3)"},
                 "A5": {"v": "Share"}, "B5": {"v": "0.25", "fmt": "percent"},
                 "A6": {"v": "Due"}, "B6": {"v": "2026-12-20", "fmt": "date"},
                 "A7": {"v": "Paid"}, "B7": {"v": "TRUE"},
                 "A8": {"v": "Cross"}, "B8": {"v": "=Notes!A1*2"},
                 "A9": {"v": "=not a formula, just text"},
             }},
            {"name": "Notes", "cells": {"A1": {"v": "21"}}},
        ]})


def test_ods_export_roundtrips_values_formulas_and_types():
    from backend.document_export import export_document
    from backend.spreadsheet import import_ods

    out = export_document("Budget", _workbook(), "sheet", "ods")
    assert out.filename == "Budget.ods"
    assert out.media_type == \
        "application/vnd.oasis.opendocument.spreadsheet"
    members = _members(out.data)
    content = members["content.xml"].decode()
    # Formula in OpenDocument syntax with its cached value alongside.
    assert "of:=SUM([.B2:.B3])" in content
    # Without the of: namespace declaration LibreOffice reads every
    # formula as Err:510 (proven against the real app).
    assert "xmlns:of=" in content
    assert 'office:value="160.5"' in content
    assert "[Notes.A1]" in content
    assert 'office:value-type="percentage"' in content
    assert 'office:date-value="2026-12-20"' in content
    assert 'office:boolean-value="true"' in content
    # Column width + frozen header row travel with the file.
    assert "column-width" in content
    assert "VerticalSplit" in members["settings.xml"].decode()
    wb = import_ods(out.data)
    assert [s["name"] for s in wb["sheets"]] == ["Budget", "Notes"]
    cells = wb["sheets"][0]["cells"]
    assert cells["A2"]["v"] == "Pens"
    assert cells["B2"]["v"] == "40"
    assert cells["B4"]["v"] == "=SUM(B2:B3)"
    assert cells["B5"] == {"v": "0.25", "fmt": "percent"}
    assert cells["B6"] == {"v": "2026-12-20", "fmt": "date"}
    assert cells["B7"]["v"] == "TRUE"
    assert cells["B8"]["v"] == "=Notes!A1*2"
    # Text that merely starts with '=' stays text, never a formula.
    assert cells["A9"]["v"] == "=not a formula, just text"
    assert wb["sheets"][1]["cells"]["A1"]["v"] == "21"


def test_ods_export_labels_what_it_does_not_carry():
    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook

    content = serialize_workbook({
        "sangam_sheet": 1,
        "sheets": [{"name": "S", "cells": {"A1": {"v": "1"}},
                    "charts": [{"kind": "bar", "range": "A1:B3",
                                "title": "Sales"}],
                    "filter": [{"col": 1, "text": "x"}],
                    "print_areas": ["A1:B3"]}]})
    out = export_document("S", content, "sheet", "ods")
    # P22-OFFICE carries filter + print areas; this chart plots no
    # numbers, so it alone is labelled in the note.
    body = _members(out.data)["content.xml"].decode()
    assert "table:print-ranges=" in body
    assert "<table:database-ranges>" in body
    assert "chart" in out.note.lower()


def test_ods_from_plain_rows_and_odt_from_sheet(tmp_path):
    from backend.document_export import export_document
    from backend.spreadsheet import import_ods

    out = export_document("List", "name,cost\npens,40\n", "sheet", "ods")
    wb = import_ods(out.data)
    assert wb["sheets"][0]["cells"]["B2"]["v"] == "40"
    doc = export_document("Budget", _workbook(), "sheet", "odt")
    text = _extract(tmp_path, doc.data, "odt")
    assert "| Item | Cost |" in text and "160.5" in text


_SLIDES_MD = (
    "# Welcome\n- First point\n- Second point\n"
    "> Speaker notes: Greet everyone warmly.\n> Mention the agenda.\n"
    "\n---\n\n# Numbers\n- Revenue up\n"
)


def test_odp_export_markdown_slides_with_speaker_notes(tmp_path):
    from backend.document_export import export_document

    out = export_document("Talk", _SLIDES_MD, "slides", "odp")
    assert out.filename == "Talk.odp"
    assert out.media_type == \
        "application/vnd.oasis.opendocument.presentation"
    content = _members(out.data)["content.xml"].decode()
    assert content.count("<draw:page ") == 2
    assert "<presentation:notes>" in content
    text = _extract(tmp_path, out.data, "odp")
    assert "# Slide 1" in text and "Welcome" in text
    assert "First point" in text
    assert "Speaker notes: Greet everyone warmly. Mention the agenda." \
        in text
    # Notes are notes — not a visible bullet on the slide itself.
    assert text.count("Greet everyone") == 1


def _deck() -> dict:
    png = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQ"
           "AAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aK1sAAAAASUVORK5CYII=")
    return {
        "sangam_slides": 1, "theme": "paper",
        "slides": [
            {"id": "s1", "layout": "title", "notes": "Welcome everyone",
             "blocks": [
                 {"id": "b1", "kind": "text", "x": 8, "y": 30, "w": 84,
                  "h": 22, "text": "My talk", "size": 44, "bold": True,
                  "align": "center"},
                 {"id": "b2", "kind": "shape", "shape": "rect", "x": 40,
                  "y": 58, "w": 20, "h": 2, "fill": "#8A4B12"}]},
            {"id": "s2", "layout": "title-points", "notes": "",
             "blocks": [
                 {"id": "b3", "kind": "text", "x": 6, "y": 6, "w": 88,
                  "h": 14, "text": "Main idea", "size": 32, "bold": True},
                 {"id": "b4", "kind": "image", "x": 66, "y": 24, "w": 28,
                  "h": 40, "src": png, "alt": "A small square"},
                 {"id": "b5", "kind": "image", "x": 6, "y": 24, "w": 28,
                  "h": 40, "src": "https://example.org/x.png",
                  "alt": "Remote"}]},
        ]}


def test_odp_export_deck_positioned_with_picture_and_notes(tmp_path):
    from backend.document_export import export_document

    out = export_document("My talk", json.dumps(_deck()), "slides", "odp")
    members = _members(out.data)
    content = members["content.xml"].decode()
    assert content.count("<draw:page ") == 2
    assert "My talk" in content and "Main idea" in content
    assert "Welcome everyone" in content
    pictures = [name for name in members if name.startswith("Pictures/")]
    assert len(pictures) == 1  # uploaded picture embedded
    assert pictures[0] in members["META-INF/manifest.xml"].decode()
    # The linked picture is not fetched, and the note says so.
    assert "not embedded" in out.note
    text = _extract(tmp_path, out.data, "odp")
    assert "My talk" in text and "Speaker notes: Welcome everyone" in text


def test_odf_formats_listed_and_unknown_still_refused():
    import pytest
    from backend.document_export import FORMATS, DocumentExportError, export_document

    assert {"odt", "ods", "odp"} <= set(FORMATS)
    with pytest.raises(DocumentExportError):
        export_document("T", "hello", "doc", "odf")
    with pytest.raises(DocumentExportError):
        export_document("T", "   ", "doc", "odt")


def test_inline_formatting_survives_docx_and_html():
    from backend.document_export import export_document
    from docx import Document

    out = export_document("Report", _DOC, "doc", "docx")
    doc = Document(io.BytesIO(out.data))
    runs = [run for para in doc.paragraphs for run in para.runs]
    bold = [r.text for r in runs if r.bold]
    italic = [r.text for r in runs if r.italic]
    assert "strongly" in bold
    assert "quarter" in italic
    # The link is a real hyperlink, not bare label text.
    rels = [rel.target_ref for rel in doc.part.rels.values()
            if "hyperlink" in rel.reltype]
    assert "https://example.org/ledger" in rels
    assert "**" not in "\n".join(p.text for p in doc.paragraphs)

    html = export_document("Report", _DOC, "doc", "html").data.decode()
    assert "<strong>strongly</strong>" in html
    assert "<em>quarter</em>" in html
    assert '<a href="https://example.org/ledger">the ledger</a>' in html
    assert "<code>code</code>" in html


def test_inline_formatting_never_injects_html_or_bad_links():
    from backend.document_export import export_document

    nasty = ("Para with <script>alert(1)</script> and "
             "[click](javascript:alert(1)) and **bold <b>x</b>**.\n")
    html = export_document("T", nasty, "doc", "html").data.decode()
    assert "<script>" not in html
    assert "javascript:" not in html
    # Round S-B: the simple <b> the preview renders is bold in
    # the export too; script tags and script links stay inert.
    assert "<strong>x</strong>" in html
    assert "&lt;script&gt;" in html


def test_markdown_speaker_notes_become_real_pptx_notes():
    from backend.document_export import export_document
    from pptx import Presentation

    out = export_document("Talk", _SLIDES_MD, "slides", "pptx")
    prs = Presentation(io.BytesIO(out.data))
    assert len(prs.slides._sldIdLst) == 2
    first = prs.slides[0]
    notes = first.notes_slide.notes_text_frame.text
    assert "Greet everyone warmly." in notes
    assert "Mention the agenda." in notes
    body = "\n".join(shape.text_frame.text for shape in first.shapes
                     if shape.has_text_frame)
    assert "Greet everyone" not in body  # not a visible bullet
    assert "First point" in body


def test_deck_markdown_roundtrip_keeps_speaker_notes():
    from backend.slide_deck import deck_to_markdown, markdown_to_deck

    deck = markdown_to_deck(deck_to_markdown(
        {"sangam_slides": 1, "theme": "paper", "slides": [
            {"id": "s1", "layout": "title-points",
             "notes": "Say this slowly.\nThen pause.",
             "blocks": [
                 {"id": "b1", "kind": "text", "x": 6, "y": 6, "w": 88,
                  "h": 14, "text": "Heading", "size": 32, "bold": True},
                 {"id": "b2", "kind": "text", "x": 6, "y": 24, "w": 88,
                  "h": 60, "text": "• Point", "size": 20}]}]}))
    assert deck["slides"][0]["notes"] == "Say this slowly.\nThen pause."
    texts = [b.get("text", "") for b in deck["slides"][0]["blocks"]]
    assert not any("Speaker notes" in t for t in texts)


def test_unicode_title_keeps_its_name_in_download():
    from backend.document_export import export_document

    out = export_document("मेरी रिपोर्ट 2026", "# नमस्ते\n", "doc", "odt")
    assert out.filename == "मेरी_रिपोर्ट_2026.odt"
    # Path separators and header-breaking characters never survive.
    out = export_document('a/b\\c"d', "hello", "doc", "txt")
    assert "/" not in out.filename and '"' not in out.filename
