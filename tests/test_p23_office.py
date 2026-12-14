"""P23-OFFICE: imported sheets keep what they say.

Daily-driver gaps found by probing unseen states: a UTF-16 CSV (what
Excel's "Unicode text" save produces) imported as NUL-filled garbage,
cp1252 smart quotes became control characters, pipe-delimited files
came in as one column, an Excel date-time lost its time, cell links
and comments vanished on import, a hidden sheet came back visible on
export, a code like 00123 was silently renumbered to 123 everywhere,
and text starting with +/@/- gained a visible apostrophe in Excel.
"""
from __future__ import annotations

import datetime
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb(cells, **sheet):
    return {"sangam_sheet": 1, "active": 0,
            "sheets": [{"name": "Sheet1", "cells": cells, **sheet}]}


def _xlsx_bytes(build) -> bytes:
    from openpyxl import Workbook
    book = Workbook()
    build(book)
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------- CSV import
def test_csv_import_decodes_utf16_and_cp1252_and_pipe():
    from backend.spreadsheet import import_csv
    text = "name,city\nRam,Delhi\n"
    for encoding in ("utf-16", "utf-16-be"):
        data = text.encode(encoding)
        if encoding == "utf-16-be":
            data = b"\xfe\xff" + data
        cells = import_csv(data)["sheets"][0]["cells"]
        assert cells["A1"]["v"] == "name", encoding
        assert cells["B2"]["v"] == "Delhi", encoding
    cells = import_csv(
        b"name,note\nRam,\x93hello\x94 \x96 ok \x80\n"
    )["sheets"][0]["cells"]
    assert cells["B2"]["v"] == "“hello” – ok €"
    cells = import_csv(b"name|city\nRam|Delhi\n")["sheets"][0]["cells"]
    assert cells["B1"]["v"] == "city" and cells["B2"]["v"] == "Delhi"


# ------------------------------------------------- codes stay codes (00123)
def test_leading_zero_codes_stay_text_but_still_add_up():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_csv,
        export_xlsx,
        import_xlsx,
        normalize_workbook,
    )
    wb = normalize_workbook(_wb({
        "A1": {"v": "00123"}, "A2": {"v": "00456"},
        "A3": {"v": "=SUM(A1:A2)"}, "A4": {"v": "=A1+1"},
        "A5": {"v": "=COUNT(A1:A2)"}, "B1": {"v": "0.5"},
        "B2": {"v": "0"}, "B3": {"v": "-007"},
    }))
    values = evaluate_workbook(wb)[0]
    assert values["A1"] == "00123" and values["A2"] == "00456"
    assert values["A3"] == 579 and values["A4"] == 124
    assert values["A5"] == 2
    assert values["B1"] == 0.5 and values["B2"] == 0
    assert values["B3"] == "-007"
    assert b"00123" in export_csv(wb)
    back = import_xlsx(export_xlsx(wb))["sheets"][0]["cells"]
    assert back["A1"]["v"] == "00123" and back["B3"]["v"] == "-007"


def test_plus_at_minus_text_has_no_visible_apostrophe_in_excel():
    from backend.spreadsheet import export_xlsx, import_xlsx
    wb = _wb({"A1": {"v": "+91 99999"}, "A2": {"v": "@handle"},
              "A3": {"v": "-5 degrees"}})
    data = export_xlsx(wb)
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(data)).active
    assert ws["A1"].value == "+91 99999"
    assert ws["A2"].value == "@handle"
    assert ws["A3"].value == "-5 degrees"
    back = import_xlsx(data)["sheets"][0]["cells"]
    assert back["A1"]["v"] == "+91 99999"
    assert back["A2"]["v"] == "@handle"


# ------------------------------------------- Excel time / link / note / hidden
def _rich_xlsx() -> bytes:
    from openpyxl.comments import Comment

    def build(book):
        ws = book.active
        ws.title = "Data"
        ws["A1"] = datetime.datetime(2026, 12, 14, 15, 30, 45)
        ws["A2"] = datetime.datetime(2026, 12, 14)
        ws["B1"] = "Sangam site"
        ws["B1"].hyperlink = "https://example.com/sangam"
        ws["B2"] = "total"
        ws["B2"].comment = Comment("check with accounts", "Abhi")
        ws["B3"] = "plain"
        ws["B3"].hyperlink = "javascript:alert(1)"
        secret = book.create_sheet("Secret")
        secret.sheet_state = "veryHidden"
        secret["A1"] = "hidden data"
    return _xlsx_bytes(build)


def test_xlsx_import_keeps_time_link_note_and_hidden_sheet():
    from backend.spreadsheet import import_xlsx
    wb = import_xlsx(_rich_xlsx())
    sheet = wb["sheets"][0]
    assert sheet["cells"]["A1"]["v"] == "2026-12-14 15:30:45"
    assert sheet["cells"]["A2"]["v"] == "2026-12-14"
    assert sheet["cells"]["B1"]["link"] == "https://example.com/sangam"
    assert sheet["cells"]["B2"]["note"] == "check with accounts"
    # A script link is never carried into Sangam.
    assert "link" not in sheet["cells"]["B3"]
    assert wb["sheets"][1].get("hidden") is True


def test_xlsx_export_restores_link_note_and_hidden_sheet():
    from backend.spreadsheet import export_xlsx, import_xlsx
    wb = import_xlsx(_rich_xlsx())
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(export_xlsx(wb)))
    ws = book["Data"]
    assert ws["B1"].hyperlink.target == "https://example.com/sangam"
    assert ws["B2"].comment.text == "check with accounts"
    assert book["Secret"].sheet_state in ("hidden", "veryHidden")
    back = import_xlsx(export_xlsx(wb))
    assert back["sheets"][0]["cells"]["B1"]["link"] == \
        "https://example.com/sangam"
    assert back["sheets"][1].get("hidden") is True


def test_ods_round_trip_keeps_link_note_hidden_and_time():
    from backend.spreadsheet import export_ods, import_ods, import_xlsx
    wb = import_xlsx(_rich_xlsx())
    data, _note = export_ods(wb, "Rich")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        content = zf.read("content.xml").decode()
    assert "https://example.com/sangam" in content
    assert "check with accounts" in content
    back = import_ods(data)
    sheet = back["sheets"][0]
    assert sheet["cells"]["B1"].get("link") == \
        "https://example.com/sangam"
    assert sheet["cells"]["B2"].get("note") == "check with accounts"
    assert sheet["cells"]["A1"]["v"] == "2026-12-14 15:30:45"
    assert back["sheets"][1].get("hidden") is True


def test_ods_import_keeps_datetime_time():
    # A LibreOffice-style date cell whose value carries a time.
    from backend.spreadsheet import export_ods, import_ods
    wb = _wb({"A1": {"v": "2026-12-14 09:05", "fmt": "date"}})
    data, _ = export_ods(wb, "T")
    back = import_ods(data)
    assert back["sheets"][0]["cells"]["A1"]["v"] == "2026-12-14 09:05"


def test_normalize_bounds_link_and_note_and_keeps_empty_note_cell():
    from backend.spreadsheet import normalize_workbook
    wb = normalize_workbook(_wb({
        "A1": {"v": "", "note": "only a note"},
        "A2": {"v": "x", "link": "javascript:alert(1)"},
        "A3": {"v": "y", "link": "https://example.com/" + "a" * 3000},
        "A4": {"v": "z", "note": "n" * 5000},
    }, hidden=True))
    sheet = wb["sheets"][0]
    assert sheet["cells"]["A1"]["note"] == "only a note"
    assert "link" not in sheet["cells"]["A2"]
    assert "link" not in sheet["cells"]["A3"]
    assert len(sheet["cells"]["A4"]["note"]) <= 2000
    assert sheet["hidden"] is True


def test_csv_export_note_labels_what_csv_cannot_carry():
    import json as _json

    from backend.document_export import export_document
    from backend.spreadsheet import serialize_workbook
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "One", "cells": {
            "A1": {"v": "site", "link": "https://example.com",
                   "note": "check"}}},
        {"name": "Two", "hidden": True, "cells": {"A1": {"v": "x"}}},
    ]}
    result = export_document("Book", serialize_workbook(wb),
                             "sheet", "csv")
    assert "first sheet" in result.note
    assert "link" in result.note and "note" in result.note
    plain = export_document(
        "Book", _json.dumps(_wb({"A1": {"v": "x"}})), "sheet", "csv")
    assert plain.note == ""


# ------------------------------------------------------------ JS mirror
def test_js_core_preserves_link_note_hidden_and_codes():
    script = """
import { evaluateWorkbook, parseWorkbook, serializeWorkbook }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = parseWorkbook(JSON.stringify({sangam_sheet:1,sheets:[
 {name:'Data',hidden:true,cells:{A1:{v:'00123'},A2:{v:'00456'},
  A3:{v:'=SUM(A1:A2)'},B1:{v:'site',link:'https://example.com'},
  B2:{v:'total',note:'check'},B3:{v:'x',link:'javascript:alert(1)'}}},
 {name:'Two',cells:{A1:{v:'1'}}}]}));
const vals = evaluateWorkbook(wb)[0];
console.log(JSON.stringify({vals, round: JSON.parse(serializeWorkbook(wb))}));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=_ROOT, capture_output=True,
                         text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["vals"]["A1"] == "00123" and got["vals"]["A3"] == 579
    sheet = got["round"]["sheets"][0]
    assert sheet["hidden"] is True
    assert sheet["cells"]["B1"]["link"] == "https://example.com"
    assert sheet["cells"]["B2"]["note"] == "check"
    assert "link" not in sheet["cells"]["B3"]
