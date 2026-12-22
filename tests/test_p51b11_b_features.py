"""P51 batch11 agent B: features depth, new defects.

Probed documents/analyze/code-run/media/automation plain
no-engine states and Hindi/Hinglish end to end. Held: Hindi
code-run output + plain syntax/divide/input errors, video/
music no-provider states, Hindi automation create (batch10),
office exports. Defects fixed:

- Fraction + सौ ("डेढ़ सौ रुपये" = 150) extracted as the
  contained "सौ रुपये" in documents (a smaller amount than
  stated; "पौने तीन सौ रुपये" as "तीन सौ रुपये", larger),
  typed text in Analyze and #VALUE! in the sheet, while
  "डेढ़ लाख" worked everywhere. Hinglish "dedh sau" likewise.
- रूपये/रूपए spelling and rupee-first "रुपया 500" extracted
  as nothing / typed text / #VALUE! in all three surfaces.
- Word-number amounts ("पाँच लाख", "paanch lakh", "पाँच सौ")
  typed text in Analyze and #VALUE! in the sheet while digit
  "5 lakh" counted; documents needed the rupee word.
- Abbreviated/ordinal dates ("15 Aug 2026", "15th August
  2026", "Aug 15th, 2026", "15-08-2026", "15 अगस्त, 2026")
  extracted as nothing in documents, charted as categories
  in Analyze and #VALUE! in sheet YEAR/DATEVALUE.
- Chunked TTS no-engine state said only "No TTS engine
  available." with no next step (plain synthesize had one).
- Instant twins "dedh sau kitna hota hai" / "डेढ़ सौ कितना
  होता है" and "parso kaun sa din hai" fell through.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _sheet(cells, ref):
    from backend.spreadsheet import (
        evaluate_workbook, normalize_workbook)

    wb = normalize_workbook({"sangam_sheet": 1, "active": 0,
                             "sheets": [{"name": "Sheet1",
                                         "cells": {
                                             k: {"v": v} for k, v
                                             in cells.items()}}]})
    return evaluate_workbook(wb)[0][ref]


def test_sau_fractions_and_rupee_forms_everywhere():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text, expected in [
            ("डेढ़ सौ रुपये दिए।", "डेढ़ सौ रुपये"),
            ("सवा सौ रुपये।", "सवा सौ रुपये"),
            ("पौने तीन सौ रुपये।", "पौने तीन सौ रुपये"),
            ("साढ़े चार सौ रुपये।", "साढ़े चार सौ रुपये"),
            ("500 रूपये।", "500 रूपये"),
            ("500 रूपए।", "500 रूपए"),
            ("रुपया 500 दिए।", "रुपया 500"),
            ("रूपये 500 दिए।", "रूपये 500"),
            ("बजट पाँच लाख है।", "पाँच लाख")]:
        assert expected in extract_entities(text)["money"], text
    # The contained wrong reading never appears alongside.
    assert "सौ रुपये" not in extract_entities(
        "डेढ़ सौ रुपये।")["money"]
    assert "तीन सौ रुपये" not in extract_entities(
        "पौने तीन सौ रुपये।")["money"]
    # Bare quantity / plain words still never count as money.
    assert extract_entities("डेढ़ सौ लोग आए।")["money"] == []
    assert extract_entities("पाँच लोग आए।")["money"] == []

    dataset = parse_csv(
        "n,amt\nA,डेढ़ सौ\nB,सवा सौ\nC,dedh sau\nD,500 रूपये\n"
        "E,रुपया 500\nF,पाँच लाख\nG,paanch lakh\nH,पाँच सौ\n")
    amounts = [row["amt"] for row in dataset.rows]
    assert amounts == [150.0, 125.0, 150.0, 500.0, 500.0,
                       500000.0, 500000.0, 500.0], amounts
    # Plain words stay text.
    plain = parse_csv("n,amt\nA,paanch\nB,do\n")
    assert plain.columns[1].kind == "text"

    for cell, value in [("डेढ़ सौ", 151), ("dedh sau", 151),
                        ("पौने तीन सौ", 276),
                        ("500 रूपये", 501), ("रुपया 500", 501),
                        ("पाँच लाख", 500001),
                        ("paanch lakh", 500001),
                        ("bees hazaar", 20001)]:
        assert _sheet({"A1": cell, "B1": "=A1+1"}, "B1") == value, cell
    assert _sheet({"A1": "paanch", "B1": "=A1+1"},
                  "B1") == "#VALUE!"


def test_abbreviated_ordinal_dates_everywhere():
    from backend.data_analysis import parse_csv, recommend_chart
    from backend.document_capability import extract_entities

    for text in ("15 Aug 2026", "Aug 15 2026", "15th August 2026",
                 "August 15th, 2026", "1st January 2027",
                 "15-08-2026", "15.08.2026", "15 अगस्त, 2026",
                 "15 August, 2026"):
        assert text in extract_entities(
            f"मीटिंग {text} को है।")["dates"], text
    # Impossible dates still refuse.
    assert extract_entities("31st February 2026")["dates"] == []
    assert extract_entities("31-02-2026")["dates"] == []

    dataset = parse_csv(
        "date,amt\n16th Aug 2026,200\n15th Aug 2026,100\n")
    chart = recommend_chart(dataset)
    assert chart["kind"] == "line", chart
    assert [row["label"] for row in chart["chart"]["rows"]] == [
        "15th Aug 2026", "16th Aug 2026"]

    for cell in ("15th Aug 2026", "Aug 15th, 2026",
                 "15 August, 2026", "15 अगस्त, 2026"):
        assert _sheet({"A1": cell, "B1": "=YEAR(A1)"},
                      "B1") == 2026, cell
    assert _sheet({"A1": "31st Feb 2026", "B1": "=YEAR(A1)"},
                  "B1") == "#VALUE!"


def test_chunked_tts_plain_no_engine_state():
    from backend.voice.service import (
        VoiceError, reset_voice_for_testing, synthesize_chunked)

    reset_voice_for_testing()
    try:
        synthesize_chunked("नमस्ते दुनिया। यह एक परीक्षण है।")
    except VoiceError as exc:
        message = str(exc)
    else:  # pragma: no cover - an engine exists here
        return
    assert "nothing was spoken" in message
    assert "Settings" in message


def test_instant_sau_and_parso_twins():
    from backend.instant_commands import (
        parse_instant_command as p)

    assert p("dedh sau kitna hota hai") == {
        "command": "indian_scale", "value": 1.5,
        "word": "hundred", "scale": 100}
    assert p("डेढ़ सौ कितना होता है") == {
        "command": "indian_scale", "value": 1.5,
        "word": "hundred", "scale": 100}
    assert p("sava sau kitna hota hai") == {
        "command": "indian_scale", "value": 1.25,
        "word": "hundred", "scale": 100}
    assert p("parso kaun sa din hai") == {
        "command": "relative_date", "days": 2}
    assert p("sau ki kahani") is None
