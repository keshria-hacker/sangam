"""P51 batch12 agent B: features depth, new defects.

Probed documents/analyze/sheet/research/automation/media/
design/voice/telling/night/QR, Hindi/Hinglish, plain
no-model/no-engine states. Held: QR pairing Hindi device
name + LAN ranking, research/automation plain refusals
(earlier batches), media no-engine states. Defects fixed:

- Roman "500 rupaye" / "rupaye 500" extracted as nothing in
  documents, typed text in Analyze, #VALUE! in the sheet,
  while "500 rupees" / "500 रुपये" worked everywhere.
- Hinglish/English word money ("ek lakh rupaye", "paanch
  lakh", "five lakh rupees", "ten thousand rupees") and
  Hinglish fractions ("dedh hazaar rupaye", "sava do lakh")
  invisible in documents; English word amounts typed text /
  #VALUE! in Analyze/sheet. Plain quantities ("five hundred
  people", "do sau log") still never count.
- Paise amounts ("500 paise", "50 पैसे", "pachaas paise",
  "500 rupees 50 paise" truncated to the rupee part)
  invisible/truncated in documents, typed text / #VALUE!
  elsewhere. Paise read in rupees (500 paise = 5), stated
  in Analyze assumptions.
- "500 dollars" / "500 euros" invisible while "$500" counted.
- Instant twins: Hindi/Hinglish paise conversion, fraction/
  word unit amounts ("aadha kilo me kitne gram"), "1 liter
  me kitne ml" / "100 cm me kitne meter", "aaj kaun si
  tarikh hai" / "parso kya din hoga" fell through.
- Telling/night quiet times in Hindi ("रात 10 बजे", "subah
  7 baje", Devanagari digits) refused/corrupt while "10pm"
  worked.
- Doctor (shown on Home) named env vars and leaked raw
  exception text in database/workspace/tool-server checks.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _sheet(cells, ref):
    from backend.spreadsheet import evaluate_workbook, normalize_workbook

    wb = normalize_workbook({"sangam_sheet": 1, "active": 0,
                             "sheets": [{"name": "Sheet1",
                                         "cells": {
                                             k: {"v": v} for k, v
                                             in cells.items()}}]})
    return evaluate_workbook(wb)[0][ref]


def test_roman_rupee_and_word_money_everywhere():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text, expected in [
            ("500 rupaye diye", "500 rupaye"),
            ("rupaye 500 diye", "rupaye 500"),
            ("ek lakh rupaye", "ek lakh rupaye"),
            ("paanch lakh rupaye", "paanch lakh rupaye"),
            ("five lakh rupees budget", "five lakh rupees"),
            ("ten thousand rupees", "ten thousand rupees"),
            ("five hundred rupees", "five hundred rupees"),
            ("dedh hazaar rupaye", "dedh hazaar rupaye"),
            ("sava do lakh", "sava do lakh"),
            ("paune chaar hazaar rupaye",
             "paune chaar hazaar rupaye"),
            ("500 dollars diye", "500 dollars")]:
        assert expected in extract_entities(text)["money"], text
    # Plain quantities still never count as money.
    for text in ("five hundred people", "do sau log aaye",
                 "ten thousand people", "five people",
                 "aadha kilo aalu"):
        assert extract_entities(text)["money"] == [], text

    dataset = parse_csv(
        "n,amt\nA,500 rupaye\nB,rupaye 500\nC,five lakh\n"
        "D,ten thousand\nE,500 dollars\n")
    assert [row["amt"] for row in dataset.rows] == [
        500.0, 500.0, 500000.0, 10000.0, 500.0]
    plain = parse_csv("n,amt\nA,five\nB,paanch\n")
    assert plain.columns[1].kind == "text"

    for cell, value in [("500 rupaye", 501), ("rupaye 500", 501),
                        ("five lakh", 500001),
                        ("ten thousand", 10001),
                        ("500 dollars", 501)]:
        assert _sheet({"A1": cell, "B1": "=A1+1"}, "B1") == value, cell
    assert _sheet({"A1": "five", "B1": "=A1+1"}, "B1") == "#VALUE!"


def test_paise_amounts_everywhere():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text, expected in [
            ("500 paise diye", "500 paise"),
            ("50 पैसे", "50 पैसे"),
            ("pachaas paise", "pachaas paise"),
            ("पचास पैसे", "पचास पैसे"),
            ("500 rupees 50 paise", "500 rupees 50 paise"),
            ("500 रुपये 50 पैसे", "500 रुपये 50 पैसे")]:
        assert expected in extract_entities(text)["money"], text
    # The truncated rupee-only reading never appears alongside.
    assert "500 rupees" not in extract_entities(
        "500 rupees 50 paise")["money"]

    dataset = parse_csv(
        "n,amt\nA,500 paise\nB,50 पैसे\nC,pachaas paise\n"
        "D,500 rupees 50 paise\n")
    assert [row["amt"] for row in dataset.rows] == [
        5.0, 0.5, 0.5, 500.5]
    assert any("Paise amounts read in rupees" in note
               for note in dataset.assumptions)

    assert _sheet({"A1": "500 paise", "B1": "=A1+1"}, "B1") == 6.0
    assert _sheet({"A1": "500 rupees 50 paise",
                   "B1": "=A1+1"}, "B1") == 501.5


def test_instant_paise_unit_and_date_twins():
    from backend.instant_commands import parse_instant_command as p
    from backend.instant_commands import run_instant_command

    assert p("500 rupaye me kitne paise hote hain") == {
        "command": "paise_calc", "amount": 500.0,
        "to_rupees": False}
    assert p("५०० रुपये में कितने पैसे होते हैं") == {
        "command": "paise_calc", "amount": 500.0,
        "to_rupees": False}
    assert p("500 paise me kitne rupaye") == {
        "command": "paise_calc", "amount": 500.0,
        "to_rupees": True}
    for ask, answer in (
            ("aadha kilo me kitne gram", "500 g"),
            ("dedh liter me kitne ml", "1,500 ml"),
            ("1 liter me kitne ml", "1,000 ml"),
            ("100 cm me kitne meter", "1 m"),
            ("do ghante me kitne minute", "120 minute"),
            ("paune do kilo me kitne gram", "1,750 g")):
        result = asyncio.run(run_instant_command(
            None, user_id="1", text=ask))
        assert result["handled"] and answer in result["message"], (
            ask, result)
    assert p("aaj kaun si tarikh hai") == {"command": "date"}
    assert p("parso kya din hoga") == {
        "command": "date", "offset_days": 2}
    assert p("tarikh ki kahani") is None
    assert p("aadha kilo aalu") is None


def test_hindi_quiet_times_and_plain_doctor():
    from backend.telling import parse_quiet_time, validate_prefs

    assert parse_quiet_time("रात 10 बजे") == time(22, 0)
    assert parse_quiet_time("रात १० बजे") == time(22, 0)
    assert parse_quiet_time("subah 7 baje") == time(7, 0)
    assert parse_quiet_time("shaam 7:30 baje") == time(19, 30)
    assert parse_quiet_time("dopahar 2 baje") == time(14, 0)
    assert parse_quiet_time("रात 12 बजे") == time(0, 0)
    assert parse_quiet_time("dopahar 12 baje") == time(12, 0)
    assert parse_quiet_time("१०:००") == time(10, 0)
    assert parse_quiet_time("रात 13 बजे") is None
    assert parse_quiet_time("25:00") is None
    prefs = validate_prefs({"quiet_start": "रात 10 बजे",
                            "quiet_end": "subah 7 baje"})
    assert prefs["quiet_start"] == "22:00"
    assert prefs["quiet_end"] == "07:00"

    from backend.doctor import _db_checks, _local_checks

    checks = asyncio.run(_db_checks(None)) + _local_checks()
    blob = " ".join(
        f"{c['detail']} {c.get('fix_hint') or ''}" for c in checks)
    for jargon in ("DATABASE_URL", "WORKSPACE_ROOT",
                   "MCP_SERVERS_JSON"):
        assert jargon not in blob
