"""Round AH lane D: create journeys — downloads whole + honest,
exports keep pictures/tables/links, typed words/picks survive
reload, plain errors.

Defects reproduced before fixing:
- A sheet exported as PowerPoint/OpenDocument slides held the
  raw workbook JSON as slide words (every format is offered for
  every artifact in the export menu).
- A chart artifact exported as raw JSON in every format instead
  of its title and numbers as a table (drawn in HTML).
- Sheet cell links vanished silently in Word/OpenDocument/PDF
  (HTML/Markdown only named the loss instead of keeping the
  link), and cell notes vanished silently in Word/OpenDocument/
  PDF/PowerPoint/slides.
- Media local-edit numbers (trim start/end, speed, …) reset on
  reload beside the kept edit pick/codes/format.
"""
import io
import json
import zipfile
from pathlib import Path

import pytest

from backend.document_export import DocumentExportError, export_document

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"

WB = {"sangam_sheet": 1, "active": 0, "sheets": [{
    "name": "Data",
    "cells": {
        "A1": {"v": "Name"}, "B1": {"v": "Site"},
        "A2": {"v": "Alpha"},
        "B2": {"v": "open", "link": "https://example.com/alpha"},
        "A3": {"v": "Beta"},
        "B3": {"v": "", "link": "https://example.com/beta"},
        "A4": {"v": "Gamma", "note": "check this"},
        "A5": {"v": "**not bold**"},
    }}]}
SHEET = json.dumps(WB)
CHART = json.dumps({"title": "Sales | 2026", "kind": "bar", "rows": [
    {"label": "Jan", "value": 10}, {"label": "Feb", "value": 20.5}]})


def _pkg(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    return b"".join(z.read(n) for n in z.namelist()
                    if n.endswith((".xml", ".rels")))


def test_sheet_slides_export_is_not_raw_json():
    result = export_document("Data", SHEET, "sheet", "odp")
    xml = _pkg(result.data)
    assert b"sangam_sheet" not in xml
    assert b"Alpha" in xml
    # The link target rides as plain words on the slide.
    assert b"example.com/alpha" in xml
    assert "cell notes are not in this file" in result.note


def test_sheet_links_kept_in_rich_formats():
    for fmt in ("docx", "odt"):
        result = export_document("Data", SHEET, "sheet", fmt)
        xml = _pkg(result.data)
        assert b"example.com/alpha" in xml, fmt
        assert b"example.com/beta" in xml, fmt
        # A cell that merely looks like Markdown stays literal
        # (escaped runs may split the asterisks into fragments).
        assert b"not bold" in xml, fmt
        assert xml.count(b"*") >= 4, fmt
        assert "cell notes are not in this file" in result.note, fmt
    html = export_document("Data", SHEET, "sheet", "html")
    text = html.data.decode()
    assert '<a href="https://example.com/alpha">open</a>' in text
    assert '<a href="https://example.com/beta">' in text
    assert "**not bold**" in text
    assert "cell links are not" not in html.note
    assert "cell notes are not in this HTML file" in html.note
    md = export_document("Data", SHEET, "sheet", "md")
    assert "[open](https://example.com/alpha)" in md.data.decode()
    assert "cell links are not" not in md.note


def test_sheet_pdf_names_links_and_notes():
    result = export_document("Data", SHEET, "sheet", "pdf")
    assert "cell notes are not in this file" in result.note
    # Link targets print beside their label (not clickable, but
    # never silently gone) — the note must not claim otherwise.
    assert "cell links are not" not in result.note


def test_chart_export_is_title_and_table_not_raw_json():
    for fmt in ("docx", "xlsx", "odt", "ods", "odp"):
        result = export_document("Sales", CHART, "chart", fmt)
        xml = _pkg(result.data)
        assert b'"rows"' not in xml, fmt
        assert b"Jan" in xml and b"Feb" in xml, fmt
    for fmt in ("md", "txt", "csv"):
        result = export_document("Sales", CHART, "chart", fmt)
        text = result.data.decode()
        assert '"rows"' not in text, fmt
        assert "Jan" in text and "20.5" in text, fmt
    html = export_document("Sales", CHART, "chart", "html")
    text = html.data.decode()
    assert "<svg" in text and "Jan" in text
    assert '"rows"' not in text
    pdf = export_document("Sales", CHART, "chart", "pdf")
    assert pdf.data.startswith(b"%PDF")
    assert "numbers as a table" in pdf.note


def test_sheet_slides_multi_sheet_and_pipe_label():
    wb = json.loads(SHEET)
    wb["sheets"][0]["cells"]["B2"] = {
        "v": "a | b", "link": "https://example.com/a_(b)"}
    wb["sheets"].append({"name": "Other",
                         "cells": {"A1": {"v": "Elsewhere"}}})
    result = export_document("Data", json.dumps(wb), "sheet", "odp")
    xml = _pkg(result.data)
    assert b"example.com/a_(b)" in xml
    assert "only the first sheet ('Data')" in result.note
    md = export_document("Data", json.dumps(wb), "sheet", "md")
    assert "[a \\| b](<https://example.com/a_(b)>)" in \
        md.data.decode()


def test_chart_newline_label_stays_one_row():
    chart = json.dumps({"title": "Sales\n2026", "kind": "bar",
                        "rows": [{"label": "Jan\nFeb", "value": 3}]})
    md = export_document("Sales", chart, "chart", "md")
    assert "| Jan Feb | 3 |" in md.data.decode()


def test_damaged_chart_refused_plainly():
    with pytest.raises(DocumentExportError) as exc:
        export_document("Sales", "{not json", "chart", "pdf")
    assert "could not be read" in str(exc.value)
    assert "not json" not in str(exc.value)



def test_media_local_edit_numbers_survive_reload():
    src = (FE / "js/features/media/media.js").read_text(
        encoding="utf-8")
    panel = src.split("const fieldsBox", 1)[1].split(
        "data-r2-url")[0]
    assert "media-local-edit-fields" in panel
    assert "saveExtraDraft" in panel
    assert "wireExtraDraft" in panel
    # Kept numbers render back into the fields, not just storage.
    assert "fieldValues[op][key] = value" in panel
