"""P51 batch9 agent B: features depth, new defects.

Probed documents/analyze/research/media/automation/instant +
Hindi/Hinglish. Held: Hindi research plan/search, Hindi
automation create + plain trigger errors, voice/image status.
Defects fixed:

- Hindi-script money ("500 रुपये", "1 लाख", "रु. 500") was
  invisible in document entities, typed text in Analyze (no
  stats) and #VALUE! in sheet formulas, while Hinglish twins
  worked everywhere.
- "The price is Rs. 500 only." split after "Rs." (No./Approx./
  etc. likewise), so summaries dropped the amount.
- Pipe-delimited exports read as one text column in Analyze.
- Sheet YEAR/DATEVALUE over an Indian date cell (15/08/2026)
  was #VALUE! while the ISO twin worked.
- Media-gen status leaked env-var jargon ("set
  MUSIC_GEN_BASE_URL") — batch 8 cleaned voice/image only.
- Hindi instant twins fell through: kal kitni tarikh hai,
  २५ का वर्ग, 20 bhag 4, Hindi GST, 2 घंटे में कितने मिनट,
  1 km me kitne meter, verb-first reminders.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_hindi_money_everywhere():
    from backend.data_analysis import compute_stats, parse_csv
    from backend.document_capability import extract_entities
    from backend.spreadsheet import evaluate_workbook, normalize_workbook

    for text, expected in [
            ("राम ने 500 रुपये दिए।", "500 रुपये"),
            ("राम ने 500 रुपए दिए।", "500 रुपए"),
            ("बजट 1 लाख रुपये है।", "1 लाख रुपये"),
            ("बजट 10 हजार रुपये है।", "10 हजार रुपये"),
            ("बजट 2 करोड़ रुपये है।", "2 करोड़ रुपये"),
            ("कीमत रु. 500 है।", "रु. 500"),
            ("कीमत 500 रु. है।", "500 रु."),
            ("पाँच सौ रुपए दिए।", "पाँच सौ रुपए")]:
        assert expected in extract_entities(text)["money"], text

    ds = parse_csv("नाम,राशि\nराम,500 रुपये\nश्याम,1 लाख\n")
    assert ds.column_kind("राशि") == "numeric"
    assert compute_stats(ds)["columns"]["राशि"]["sum"] == 100500

    def val(cells, ref):
        wb = normalize_workbook({"sangam_sheet": 1, "active": 0,
                                 "sheets": [{"name": "Sheet1", "cells": {
                                     k: {"v": v}
                                     for k, v in cells.items()}}]})
        return evaluate_workbook(wb)[0][ref]

    assert val({"A1": "500 रुपये", "A2": "=A1+100"}, "A2") == 600
    assert val({"A1": "1 लाख", "A2": "2 लाख",
                "A3": "=SUM(A1:A2)"}, "A3") == 300000
    assert val({"A1": "रु. 500", "A2": "=A1*2"}, "A2") == 1000
    # Plain Hindi words still never count as numbers.
    assert val({"A1": "राम", "A2": "5",
                "A3": "=SUM(A1:A2)"}, "A3") == 5


def test_sentence_abbreviations_and_pipe_csv():
    from backend.data_analysis import parse_csv
    from backend.document_capability import _sentences, summarize

    text = "The price is Rs. 500 only. The tax is Rs. 90."
    assert _sentences(text) == ["The price is Rs. 500 only.",
                                "The tax is Rs. 90."]
    assert "Rs. 500" in summarize(text)["summary"]
    assert _sentences("No. 5 is ready. Go now.") == [
        "No. 5 is ready.", "Go now."]
    assert _sentences("e.g. apples etc. are fruits. They help.") == [
        "e.g. apples etc. are fruits.", "They help."]
    # etc. still ends a sentence before a capital.
    assert _sentences("Apples, bananas, etc. They help.") == [
        "Apples, bananas, etc.", "They help."]

    ds = parse_csv("name|amount\nRam|1000\nShyam|2000\n")
    assert ds.column_names == ["name", "amount"]
    assert ds.column_kind("amount") == "numeric"
    assert ds.rows[0]["amount"] == 1000


def test_sheet_indian_dates():
    from backend.spreadsheet import evaluate_workbook, normalize_workbook

    def val(cells, ref):
        wb = normalize_workbook({"sangam_sheet": 1, "active": 0,
                                 "sheets": [{"name": "Sheet1", "cells": {
                                     k: {"v": v}
                                     for k, v in cells.items()}}]})
        return evaluate_workbook(wb)[0][ref]

    assert val({"A1": "15/08/2026", "A2": "=YEAR(A1)"}, "A2") == 2026
    assert val({"A1": "15-08-2026", "A2": "=MONTH(A1)"}, "A2") == 8
    assert val({"A1": "05/08/2026", "A2": "=DAY(A1)"}, "A2") == 5
    assert str(val({"A1": '=DATEVALUE("15/08/2026")'}, "A1")) \
        == "2026-08-15"
    # Impossible / non-day-first dates are never guessed.
    assert val({"A1": "31/02/2026", "A2": "=YEAR(A1)"},
               "A2") == "#VALUE!"
    assert val({"A1": "08/15/2026", "A2": "=YEAR(A1)"},
               "A2") == "#VALUE!"


def test_media_gen_status_plain(monkeypatch):
    from backend import media_gen
    from backend.config import settings

    monkeypatch.setattr(settings, "VIDEO_GEN_BASE_URL", None)
    monkeypatch.setattr(settings, "VIDEO_GEN_API_KEY", None)
    monkeypatch.setattr(settings, "MUSIC_GEN_BASE_URL", None)
    monkeypatch.setattr(settings, "MUSIC_GEN_API_KEY", None)
    status = media_gen.media_gen_status()
    for kind in ("video", "music"):
        detail = status[kind]["detail"]
        assert "_GEN_" not in detail and "_URL" not in detail, detail
        assert "Multi-step media" in detail, detail


def test_hindi_instant_twins():
    from backend.instant_commands import parse_instant_command as p

    assert p("kal kitni tarikh hai") == {
        "command": "date", "offset_days": 1}
    assert p("कल कितनी तारीख है") == {
        "command": "date", "offset_days": 1}
    assert p("२५ का वर्ग") == {"command": "calculate",
                              "expression": "(25)*(25)"}
    assert p("20 bhag 4") == {"command": "calculate",
                              "expression": "20/4"}
    assert p("1000 रुपये पर 18% GST कितना होगा") == {
        "command": "calculate", "expression": "(18/100)*(1000)"}
    assert p("2 घंटे में कितने मिनट होते हैं") == {
        "command": "calculate", "expression": "(2)*(60)"}
    assert p("1 km me kitne meter hote hain") == {
        "command": "convert", "explicit": True,
        "text": "1 km to meter"}
    assert p("1 किलोमीटर में कितने मीटर होते हैं") == {
        "command": "convert", "explicit": True,
        "text": "1 km to meter"}
    rem = p("yaad dilao kal subah 7 baje paani peena hai")
    assert rem["command"] == "reminder"
    assert rem["title"] == "paani peena hai"
    assert rem["due"] == {"kind": "day_at", "day": "tomorrow",
                          "hour": 7, "minute": 0}
    rem = p("मुझे याद दिलाओ कल सुबह 7 बजे पानी पीना है")
    assert rem["command"] == "reminder"
    assert rem["title"] == "पानी पीना है"
    assert rem["due"] == {"kind": "day_at", "day": "tomorrow",
                          "hour": 7, "minute": 0}
    # Title-less verb-first reminder still refuses.
    assert p("yaad dilao kal subah 7 baje") is None
    assert p("मुझे याद दिलाओ कल सुबह 7 बजे") is None
