"""P22-OFFICE: ODS charts/filters/print areas + ODP picture crop.

Phase 21 exported ODS/ODP but labelled charts, filters, print areas
and picture cropping as not carried. This batch carries them in the
real OpenDocument shapes (embedded chart objects, database ranges,
print ranges, fo:clip) and reads them back on ODS import, so a
LibreOffice round-trip keeps the sheet the user made.
"""
from __future__ import annotations

import base64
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


def _members(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return {info.filename: zf.read(info.filename)
                for info in zf.infolist()}


def _rich_workbook() -> dict:
    return {
        "sangam_sheet": 1, "active": 0,
        "sheets": [{
            "name": "Marks Sheet", "freeze_rows": 1, "freeze_cols": 1,
            "col_widths": {"A": 240},
            "cells": {
                "A1": {"v": "Name"}, "B1": {"v": "Maths"},
                "C1": {"v": "English"}, "D1": {"v": "Total"},
                "A2": {"v": "Asha"}, "B2": {"v": "90"},
                "C2": {"v": "80"}, "D2": {"v": "=SUM(B2:C2)"},
                "A3": {"v": "Ravi"}, "B3": {"v": "70"},
                "C3": {"v": "60"}, "D3": {"v": "=SUM(B3:C3)"},
                "A4": {"v": "Meera"}, "B4": {"v": "95"},
                "C4": {"v": "88"}, "D4": {"v": "=SUM(B4:C4)"},
            },
            "charts": [
                {"id": "scores", "kind": "bar", "title": "Scores",
                 "range": "A1:C4", "multi": True},
                {"id": "share", "kind": "pie", "title": "Maths share",
                 "range": "A1:B4"},
                {"id": "trend", "kind": "line", "title": "Picked",
                 "range": "A1:D4", "cols": [2, 4]},
            ],
            "filter": [{"col": 1, "text": "a"}, {"col": 2, "text": "9"}],
            "print_areas": ["A1:C3", "A4:D4"],
        }],
    }


def test_ods_export_carries_print_areas_and_filter():
    from backend.spreadsheet import export_ods

    data, note = export_ods(_rich_workbook(), "Marks")
    content = _members(data)["content.xml"].decode()
    # Print areas are the table's print ranges, sheet-qualified.
    assert "table:print-ranges=" in content
    assert "'Marks Sheet'.A1:'Marks Sheet'.C3" in content
    assert "'Marks Sheet'.A4:'Marks Sheet'.D4" in content
    # The saved filter is a database range with filter buttons and
    # one contains condition per saved condition (AND semantics).
    assert "<table:database-ranges>" in content
    assert 'table:display-filter-buttons="true"' in content
    assert "'Marks Sheet'.A1:'Marks Sheet'.D4" in content
    assert content.count('table:operator="contains"') == 2
    assert 'table:field-number="0"' in content
    assert 'table:field-number="1"' in content
    assert 'table:value="a"' in content
    assert 'table:value="9"' in content
    assert "<table:filter-and>" in content
    # Ravi (70) fails the "9" condition, so his row is hidden by
    # the filter on open, like in the grid; Asha/Meera stay.
    assert content.count('table:visibility="filter"') == 1
    # Nothing left to apologise for.
    assert note == ""


def test_ods_export_carries_charts_as_embedded_objects():
    from backend.spreadsheet import export_ods

    data, note = export_ods(_rich_workbook(), "Marks")
    members = _members(data)
    content = members["content.xml"].decode()
    # Three chart frames anchored in the sheet, pointing at objects.
    assert content.count("<draw:object") == 3
    for number in (1, 2, 3):
        assert f'xlink:href="./Object {number}"' in content
        assert f"Object {number}/content.xml" in members
    manifest = members["META-INF/manifest.xml"].decode()
    assert 'manifest:full-path="Object 1/"' in manifest
    assert "application/vnd.oasis.opendocument.chart" in manifest

    bar = members["Object 1/content.xml"].decode()
    assert 'chart:class="chart:bar"' in bar
    assert "<text:p>Scores</text:p>" in bar
    # Both series point at the real cells, categories at the labels.
    assert "'Marks Sheet'.B2:'Marks Sheet'.B4" in bar
    assert "'Marks Sheet'.C2:'Marks Sheet'.C4" in bar
    assert "'Marks Sheet'.A2:'Marks Sheet'.A4" in bar
    assert "'Marks Sheet'.B1:'Marks Sheet'.B1" in bar  # series name
    # Cached local table carries the plotted values for other readers.
    assert "<text:p>Asha</text:p>" in bar
    assert 'office:value="90"' in bar

    pie = members["Object 2/content.xml"].decode()
    assert 'chart:class="chart:circle"' in pie
    assert "<text:p>Maths share</text:p>" in pie
    assert "'Marks Sheet'.B2:'Marks Sheet'.B4" in pie

    line = members["Object 3/content.xml"].decode()
    assert 'chart:class="chart:line"' in line
    # Picked columns B and D, not the C between them.
    assert "'Marks Sheet'.B2:'Marks Sheet'.B4" in line
    assert "'Marks Sheet'.D2:'Marks Sheet'.D4" in line
    assert "'Marks Sheet'.C2:'Marks Sheet'.C4" not in line
    assert note == ""


def test_ods_export_empty_chart_is_labelled_not_silent():
    from backend.spreadsheet import export_ods

    wb = {"sangam_sheet": 1, "sheets": [{
        "name": "Sheet1",
        "cells": {"A1": {"v": "Name"}, "B1": {"v": "Score"},
                  "A2": {"v": "Asha"}, "B2": {"v": "absent"}},
        "charts": [{"id": "c1", "kind": "bar", "title": "Empty",
                    "range": "A1:B2"}],
    }]}
    data, note = export_ods(wb)
    assert "Object 1/content.xml" not in _members(data)
    assert "chart" in note.lower()


def test_ods_roundtrip_keeps_charts_filter_print_freeze_widths():
    from backend.spreadsheet import export_ods, import_ods

    data, note = export_ods(_rich_workbook(), "Marks")
    assert note == ""
    sheet = import_ods(data)["sheets"][0]
    assert sheet["print_areas"] == ["A1:C3", "A4:D4"]
    assert sheet["filter"] == [{"col": 1, "text": "a"},
                                {"col": 2, "text": "9"}]
    assert sheet["freeze_rows"] == 1
    assert sheet["freeze_cols"] == 1
    assert sheet["col_widths"].get("A") == 240
    charts = sheet["charts"]
    assert [c["kind"] for c in charts] == ["bar", "pie", "line"]
    assert charts[0]["title"] == "Scores"
    assert charts[0]["range"] == "A1:C4"
    assert charts[0].get("multi") is True
    assert charts[1]["range"] == "A1:B4"
    assert charts[2]["range"] == "A1:D4"
    assert charts[2].get("cols") == [2, 4]
    # The data itself still round-trips.
    assert sheet["cells"]["D2"]["v"] == "=SUM(B2:C2)"


def _png_data_uri() -> str:
    # A real 2x2 RGB PNG built by hand (the test PIL is an OCR mock).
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


def _deck(blocks: list[dict]) -> str:
    return json.dumps({
        "sangam_slides": 1, "theme": "paper",
        "slides": [{"id": "s1", "notes": "", "blocks": blocks}]})


def test_odp_export_carries_picture_crop_and_alt_text():
    from backend.document_export import export_document

    content = _deck([{
        "id": "i1", "kind": "image", "x": 10, "y": 10, "w": 40,
        "h": 40, "src": _png_data_uri(), "alt": "Red square",
        "crop": {"l": 0.25, "t": 0.1, "r": 0.2, "b": 0.05}}])
    out = export_document("Pic", content, "slides", "odp")
    assert "crop" not in out.note.lower()
    body = _members(out.data)["content.xml"].decode()
    # fo:clip cuts rect(top, right, bottom, left) measured in the
    # picture's natural size (2x2px at 96dpi), the space
    # LibreOffice reads it in.
    natural = 2 / 96 * 2.54
    clip = (f"rect({0.1 * natural:.3f}cm, {0.2 * natural:.3f}cm, "
            f"{0.05 * natural:.3f}cm, {0.25 * natural:.3f}cm)")
    assert f'fo:clip="{clip}"' in body
    assert "Red square" in body  # alt text for screen readers


def test_pptx_export_carries_picture_alt_text(real_pil, monkeypatch):
    # python-pptx binds PIL.Image at import; point it at real Pillow
    # (the conftest OCR mock cannot read the picture).
    import pptx.parts.image as _pptx_image

    monkeypatch.setattr(_pptx_image, "PIL_Image", real_pil)
    from backend.document_export import export_document

    content = _deck([{
        "id": "i1", "kind": "image", "x": 10, "y": 10, "w": 40,
        "h": 40, "src": _png_data_uri(), "alt": "Red square"}])
    out = export_document("Pic", content, "slides", "pptx")
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    prs = Presentation(io.BytesIO(out.data))
    pics = [s for s in prs.slides[0].shapes
            if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(pics) == 1
    assert pics[0]._element.nvPicPr.cNvPr.get("descr") == "Red square"
