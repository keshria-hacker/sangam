"""Swarm E: features/documents/automation/media customer journeys.

Probed as a customer at HEAD 7e9753a6. Held: sheet formulas,
document export round-trips, image local ops, dictation cleanup.
Defects fixed:

- The visible JS sheet never learned Indian cells: SUM over
  ₹500+₹300 silently read 0 on screen and "=A1+1"/YEAR over
  15/08/2026 was #VALUE!, while the Python engine (exports)
  counted them. JS now mirrors _indian_number/_indian_date
  digit forms; Python date arithmetic accepts Indian dates.
- Analyze: one NA/N/A/null/- missing marker typed a whole
  numeric CSV column text (no statistics at all).
- An uploaded .html page reached chat as raw markup with
  script/style text; it now reads as the page reads.
- Automation triggers refused plain forms: "every day",
  "every hour/minute", "weekly on Friday at 6pm", "9am every
  day", "every Monday and Friday at 9", "first day of every
  month at 9", "nightly at 11pm", Hindi-script daily and
  time-first Hindi.
- Image edits sent common words to a provider: "rotate left",
  "turn it upside down", "flip/mirror it", "black & white",
  "make it square", "blur/sharpen it", "increase brightness
  by 20%", "more colourful", "passport size photo", "warm it
  up", Hinglish/Devanagari brightness/ulta/kala-safed.
  adjust_local also crashed on a float percent.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _sheet_val(cells, ref="A9"):
    from backend.spreadsheet import evaluate_workbook, normalize_workbook

    wb = normalize_workbook({"sangam_sheet": 1, "active": 0, "sheets": [
        {"name": "Sheet1",
         "cells": {k: {"v": v} for k, v in cells.items()}}]})
    return evaluate_workbook(wb)[0].get(ref)


def test_sheet_indian_date_arithmetic():
    assert str(_sheet_val({"A1": "15/08/2026", "A9": "=A1+1"})) \
        == "2026-08-16"
    assert str(_sheet_val({"A1": "15/08/2026", "A9": "=A1+7"})) \
        == "2026-08-22"
    assert _sheet_val({"A1": "15/08/2026", "A2": "20/08/2026",
                       "A9": "=A2-A1"}) == 5
    assert _sheet_val({"A1": "15 Aug 2026", "A2": "20 Aug 2026",
                       "A9": "=A2-A1"}) == 5
    assert str(_sheet_val({"A1": "15/08/2026", "A9": "=7+A1"})) \
        == "2026-08-22"
    # Impossible / non-day-first dates are never guessed.
    assert _sheet_val({"A1": "31/02/2026", "A9": "=A1+1"}) == "#VALUE!"
    assert _sheet_val({"A1": "08/15/2026", "A9": "=A1+1"}) == "#VALUE!"
    # Plain text arithmetic stays an error, not a date guess.
    assert _sheet_val({"A1": "Ram", "A9": "=A1+1"}) == "#VALUE!"


def test_js_sheet_indian_cells_match_python():
    script = """
import { evaluateWorkbook, normalizeWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells = {A1:{v:'₹500'},A2:{v:'₹300'},A3:{v:'1,00,000'},
  A4:{v:'500 रुपये'},A5:{v:'1 lakh'},A6:{v:'18%'},
  A7:{v:'15/08/2026'},A8:{v:'20/08/2026'},A9:{v:'(500)'},
  B1:{v:'=SUM(A1:A2)'},B2:{v:'=A3+1'},B3:{v:'=A4+100'},
  B4:{v:'=A5+1'},B5:{v:'=1000*A6'},B6:{v:'=YEAR(A7)'},
  B7:{v:'=A8-A7'},B8:{v:'=A7+7'},B9:{v:'=VALUE("₹500")'},
  B10:{v:'=DATEVALUE("15/08/2026")'},B11:{v:'=A9+1000'},
  B12:{v:'=SUM(A1:A6)'}};
const wb = normalizeWorkbook({sangam_sheet:1,active:0,
  sheets:[{name:'Sheet1',cells}]});
console.log(JSON.stringify(evaluateWorkbook(wb)[0]));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script], check=False,
        cwd=_ROOT, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    vals = json.loads(out.stdout.strip().splitlines()[-1])
    assert vals["B1"] == 800
    assert vals["B2"] == 100001
    assert vals["B3"] == 600
    assert vals["B4"] == 100001
    assert vals["B5"] == 180
    assert vals["B6"] == 2026
    assert vals["B7"] == 5
    assert str(vals["B8"]).startswith("2026-08-22")
    assert vals["B9"] == 500
    assert str(vals["B10"]).startswith("2026-08-15")
    assert vals["B11"] == 500
    # 500+300+100000+500+100000+0.18 — no silent zero drop.
    assert vals["B12"] == 201300.18


def test_analyze_missing_markers_in_numeric_column():
    from backend.data_analysis import compute_stats, parse_csv

    ds = parse_csv("name,marks\nRam,85\nShyam,NA\nMohan,90\n"
                   "Sohan,-\nGeeta,N/A\n")
    assert ds.column_kind("marks") == "numeric"
    assert [row["marks"] for row in ds.rows] == \
        [85.0, None, 90.0, None, None]
    stats = compute_stats(ds)["columns"]["marks"]
    assert stats["sum"] == 175 and stats["mean"] == 87.5
    assert any("missing-value marker" in note
               for note in ds.assumptions)
    # A text column that really contains NA is untouched.
    ds = parse_csv("country,code\nNamibia,NA\nIndia,IN\n")
    assert ds.column_kind("code") == "text"
    assert ds.rows[0]["code"] == "NA"
    # All-marker column stays text; percent design unchanged.
    ds = parse_csv("name,score\nRam,NA\nShyam,NA\n")
    assert ds.column_kind("score") == "text"
    ds = parse_csv("name,score\nRam,85%\nShyam,90%\n")
    assert ds.column_kind("score") == "text"


def test_html_upload_reads_as_page(tmp_path):
    from backend.document import extract_text

    page = tmp_path / "report.html"
    page.write_text(
        "<html><head><title>Sales Report</title>"
        "<style>.x{color:red}</style>"
        "<script>alert('secret')</script></head><body>"
        "<h1>Ram &amp; Shyam</h1><p>Budget ₹1,00,000.</p>"
        "<table><tr><td>Name</td><td>Amount</td></tr>"
        "<tr><td>Ram</td><td>1000</td></tr></table>"
        "<ul><li>one</li><li>two</li></ul></body></html>",
        encoding="utf-8")
    text = extract_text(page, "html")
    assert "Sales Report" in text
    assert "Ram & Shyam" in text
    assert "Budget ₹1,00,000." in text
    assert "Ram" in text and "1000" in text
    assert "alert" not in text and "color:red" not in text
    assert "<p>" not in text and "<td>" not in text
    # XML is data and stays raw.
    data = tmp_path / "data.xml"
    data.write_text("<root><child>value</child></root>",
                    encoding="utf-8")
    assert "<child>value</child>" in extract_text(data, "xml")


def test_automation_plain_trigger_forms():
    from backend.automations import parse_schedule, validate_automation

    now = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)  # Sunday

    def nxt(trigger):
        assert validate_automation(trigger, "agent") is None, trigger
        return parse_schedule(trigger, now=now)

    assert nxt("every day") == nxt("daily")
    assert nxt("every week") == nxt("weekly")
    assert nxt("every hour") == nxt("hourly")
    assert nxt("every minute") == datetime(2026, 12, 20, 10, 1,
                                           tzinfo=UTC)
    assert nxt("weekly on Friday at 6pm") == \
        datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
    assert nxt("9am every day") == nxt("every day at 9am")
    assert nxt("at 9am daily") == nxt("daily 9am")
    assert nxt("nightly at 11pm") == \
        datetime(2026, 12, 20, 23, 0, tzinfo=UTC)
    assert nxt("every afternoon at 3") == \
        datetime(2026, 12, 20, 15, 0, tzinfo=UTC)
    assert nxt("every Monday and Friday at 9") == \
        datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
    assert nxt("every Mon, Wed, Fri at 9am") == \
        datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
    assert nxt("every Saturday and Sunday at 10am") == \
        datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
    assert nxt("first day of every month at 9") == \
        datetime(2027, 1, 1, 9, 0, tzinfo=UTC)
    assert nxt("on 1st of every month at 9") == \
        datetime(2027, 1, 1, 9, 0, tzinfo=UTC)
    assert nxt("monthly on the 15th at 9") == \
        datetime(2027, 1, 15, 9, 0, tzinfo=UTC)
    assert nxt("प्रत्येक दिन सुबह 9 बजे") == \
        datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
    assert nxt("हर दिन सुबह 9 बजे") == \
        datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
    assert nxt("har din subah 9 baje") == \
        datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
    assert nxt("subah 7 baje roz") == \
        datetime(2026, 12, 21, 7, 0, tzinfo=UTC)
    assert nxt("shaam 6 baje har roz") == \
        datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
    assert nxt("har hafte somvaar ko 9 baje") == \
        datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
    # Impossible / unstated forms still refuse, never invent.
    for bad in ("every funday at 9", "every day at 25:00",
                "every Monday and funday at 9", "whenever",
                "every sunday", "on 32nd of every month at 9"):
        assert validate_automation(bad, "agent") is not None, bad
        assert parse_schedule(bad, now=now) is None, bad


def test_image_edit_plain_words():
    from backend.image_ops import parse_edit_instruction

    cases = {
        "rotate left": ("rotate", {"degrees": 270.0}),
        "rotate right": ("rotate", {"degrees": 90.0}),
        "turn it upside down": ("rotate", {"degrees": 180.0}),
        "photo ko ulta karo": ("rotate", {"degrees": 180.0}),
        "फोटो उल्टा करो": ("rotate", {"degrees": 180.0}),
        "flip it": ("flip", {"direction": "horizontal"}),
        "mirror it": ("flip", {"direction": "horizontal"}),
        "black & white": ("grayscale", {}),
        "kala safed karo": ("grayscale", {}),
        "make it square": ("crop_aspect",
                           {"ratio_w": 1, "ratio_h": 1}),
        "blur it": ("blur", {"radius": 2.0}),
        "sharpen it": ("adjust",
                       {"kind": "sharpness", "percent": 50}),
        "increase brightness by 20%": (
            "adjust", {"kind": "brightness", "percent": 20}),
        "decrease contrast by 10%": (
            "adjust", {"kind": "contrast", "percent": -10}),
        "increase contrast": (
            "adjust", {"kind": "contrast", "percent": 20}),
        "brightness badhao": (
            "adjust", {"kind": "brightness", "percent": 20}),
        "photo bright karo": (
            "adjust", {"kind": "brightness", "percent": 20}),
        "चमक बढ़ाओ": ("adjust",
                        {"kind": "brightness", "percent": 20}),
        "more colourful": ("adjust",
                           {"kind": "colour", "percent": 30}),
        "more colorful": ("adjust",
                          {"kind": "colour", "percent": 30}),
        "passport size photo": ("passport_size", {}),
        "passport photo": ("passport_size", {}),
        "warm it up": ("warm_cool", {"direction": "warm"}),
        "cool it down": ("warm_cool", {"direction": "cool"}),
        # Established forms unchanged.
        "rotate 90 degrees": ("rotate", {"degrees": 90.0}),
        "mirror": ("mirror_half", {"side": "left"}),
        "brighter": ("adjust",
                     {"kind": "brightness", "percent": 20}),
        "crop to square": ("crop_aspect",
                           {"ratio_w": 1, "ratio_h": 1}),
    }
    for instruction, expected in cases.items():
        assert parse_edit_instruction(instruction) == expected, \
            instruction


def test_image_adjust_float_percent(real_pil):
    import io

    from backend.image_ops import adjust_local

    buf = io.BytesIO()
    real_pil.new("RGB", (40, 30), (200, 100, 50)).save(buf, "PNG")
    images, note = adjust_local(buf.getvalue(), "brightness", 12.5)
    assert images and "12.5%" in note
    images, note = adjust_local(buf.getvalue(), "brightness", 20.0)
    assert images and "+20%" in note
