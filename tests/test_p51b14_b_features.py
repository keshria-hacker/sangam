"""P51 batch14 agent B: features depth, new defects.

Probed documents/analyze/sheet/research/automation/media/
design/voice, Hindi/Hinglish, plain no-engine states.
Defects fixed:

- Descending scale sums ("do lakh pachaas hazaar rupaye",
  "1 lakh 50 thousand rupees", "दो लाख पचास हजार रुपये",
  "paanch sau pachaas rupaye") split into two smaller
  amounts in documents and typed text / #VALUE! in
  Analyze/the sheet, while each single-scale part counted.
- "sade teen lakh" / "saadhe teen lakh" (how साढ़े is
  typed) extracted as the contained "teen lakh" — a
  smaller amount than stated — and typed text / #VALUE!.
- "1.5 hazaar rupaye" invisible everywhere while
  "1.5 lakh" / "1.5 हजार" counted.
- Instant twins: GST jodkar, percent-kam bachega,
  Hinglish temperature, feet/inch compound to cm,
  "500 rupaye ka 10 percent kitna", "sade teen ghante
  kitne minute", "2.5 kilo kitne gram" (no "me"),
  "sade teen lakh kitna hota hai".
- Plain states: connector Connect and authenticator
  enrolment named raw environment variables.
"""
from __future__ import annotations

import asyncio
import os
import sys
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


def test_compound_scale_sums_everywhere():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text in ("do lakh pachaas hazaar rupaye",
                 "ek lakh ek hazaar",
                 "1 lakh 50 thousand rupees",
                 "ek crore pachaas lakh",
                 "दो लाख पचास हजार रुपये",
                 "paanch sau pachaas rupaye",
                 "five hundred fifty rupees"):
        assert extract_entities(text)["money"] == [text], text
    # Separate amounts stay separate; plain quantities
    # still never count.
    assert extract_entities(
        "5 lakh, 50 hazaar alag")["money"] == [
        "5 lakh", "50 hazaar"]
    assert extract_entities("five hundred people")["money"] == []
    assert extract_entities("do sau log")["money"] == []

    dataset = parse_csv(
        "n,amt\nA,do lakh pachaas hazaar\n"
        "B,1 lakh 50 thousand rupees\n"
        "C,ek crore pachaas lakh\n"
        "D,paanch sau pachaas rupaye\n")
    assert [row["amt"] for row in dataset.rows] == [
        250000.0, 150000.0, 15000000.0, 550.0]
    assert _sheet({"A1": "do lakh pachaas hazaar",
                   "B1": "=A1+1"}, "B1") == 250001.0
    assert _sheet({"A1": "five hundred fifty rupees",
                   "B1": "=A1+1"}, "B1") == 551.0


def test_sade_spelling_and_decimal_hazaar():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text in ("sade teen lakh rupaye", "saadhe teen lakh",
                 "sade paanch hazaar", "1.5 hazaar rupaye",
                 "2.5 hazar"):
        assert text in extract_entities(text)["money"], text
    # The contained smaller reading never appears.
    assert "teen lakh" not in extract_entities(
        "sade teen lakh rupaye")["money"]

    dataset = parse_csv(
        "n,amt\nA,sade teen lakh\nB,saadhe teen lakh\n"
        "C,1.5 hazaar rupaye\n")
    assert [row["amt"] for row in dataset.rows] == [
        350000.0, 350000.0, 1500.0]
    assert _sheet({"A1": "sade teen lakh", "B1": "=A1+1"},
                  "B1") == 350001.0
    assert _sheet({"A1": "1.5 hazaar", "B1": "=A1+1"},
                  "B1") == 1501.0


def test_instant_twins():
    from backend.instant_commands import parse_instant_command as p
    from backend.instant_commands import run_instant_command

    assert p("1000 ka 18 percent GST jodkar kitna hoga") == {
        "command": "gst_calc", "rate": 18.0, "amount": 1000.0}
    assert p("sade teen lakh kitna hota hai")["value"] == 3.5
    for ask, answer in (
            ("1000 me se 10 percent kam kitna bachega", "900"),
            ("5 feet 6 inch kitne cm hote hain", "167.64"),
            ("100 fahrenheit kitna celsius hota hai", "37.78"),
            ("37 degree celsius fahrenheit me kitna", "98.6"),
            ("500 rupaye ka 10 percent kitna", "50"),
            ("sade teen ghante kitne minute", "210"),
            ("2.5 kilo kitne gram", "2,500")):
        result = asyncio.run(run_instant_command(
            None, user_id="1", text=ask))
        assert result["handled"] and answer in result["message"], (
            ask, result)


def test_plain_no_engine_states():
    import inspect

    from backend.api_routes import account_security_routes, connectors_routes

    blob = "\n".join(
        inspect.getsource(module)
        for module in (connectors_routes,
                       account_security_routes))
    assert "set {definition.client_id_env}" not in blob
    assert "MASTER_KEY is not configured" not in blob
