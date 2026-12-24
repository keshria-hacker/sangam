"""P51 batch16 agent B: features depth, new defects.

Probed documents/Analyze/sheet/instant commands, Hindi/
Hinglish forms, plain no-engine states. Defects fixed:

- Currency-context k / INR-Rs suffix / invoice tail
  ("₹10k" truncated to "₹10", "10k rupees" / "500 Rs"
  invisible, "500 INR" / "1.5 lakh INR" / "500/- rupaye"
  typed text / #VALUE!) and "₹10kg" (a weight) read as
  "₹10" money. A bare "10k" stays unguessed.
- The day said in words ("pandrah agast 2026", "पंद्रह
  अगस्त 2026", "fifteen August 2026", "August fifteen
  2026") invisible in documents, categories in Analyze,
  #VALUE! in the sheet; "2026/08/15" likewise in
  documents/Analyze. Impossible word-days still refuse.
- Instant Hinglish: chhoot ask without ke baad, byaj
  with a stated period, percent of a word amount
  ("das hazaar ka 5 percent"), aur-jodo/yog addition,
  GST jodkar kul, and time units ("ek hafte me kitne
  din" refused with a bogus unknown-unit "din", "ek
  saal me kitne mahine" fell through). No-rate chhoot,
  no-period byaj and varying day counts still route
  onward — never fabricated.
- Plain states: llama.cpp reasons named a raw
  environment variable and PATH.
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


def test_currency_context_k_inr_rs_invoice_tail():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text in ("₹10k", "Rs 10k", "10k rupees", "5k rupaye",
                 "500 Rs", "500 INR", "1.5 lakh INR",
                 "500/- rupaye"):
        assert extract_entities(text)["money"] == [text], text
    # A bare k has no currency context and stays unguessed;
    # a weight is not money.
    assert extract_entities("salary 10k hai")["money"] == []
    assert extract_entities("₹10kg aata")["money"] == []
    assert extract_entities("Rs 500kg")["money"] == []

    dataset = parse_csv(
        "n,amt\nA,₹10k\nB,10k rupees\nC,500 INR\n"
        "D,1.5 lakh INR\nE,500/- rupaye\n")
    assert [row["amt"] for row in dataset.rows] == [
        10000.0, 10000.0, 500.0, 150000.0, 500.0]
    assert _sheet({"A1": "₹10k", "B1": "=A1+1"}, "B1") == 10001.0
    assert _sheet({"A1": "500 INR", "B1": "=A1+1"},
                  "B1") == 501.0
    assert _sheet({"A1": "500/- rupaye", "B1": "=A1+1"},
                  "B1") == 501.0
    # Bare k stays text in the sheet too.
    assert _sheet({"A1": "10k", "B1": "=A1+1"}, "B1") == "#VALUE!"


def test_word_day_and_iso_slash_dates():
    from backend.data_analysis import parse_csv, recommend_chart
    from backend.document_capability import extract_entities

    for text in ("pandrah agast 2026", "पंद्रह अगस्त 2026",
                 "fifteen August 2026", "August fifteen 2026",
                 "iktis disambar 2026", "इकतीस दिसंबर 2026",
                 "thirty one December 2026", "2026/08/15"):
        assert extract_entities(text)["dates"] == [text], text
        assert str(_sheet({"A1": text, "B1": "=DATEVALUE(A1)"},
                          "B1")) in ("2026-08-15",
                                     "2026-12-31"), text
        dataset = parse_csv(f"dt,amt\n{text},5\n{text},6\n")
        assert recommend_chart(dataset)["kind"] == "line", text
    # Impossible word-days still refuse everywhere.
    assert extract_entities(
        "iktis farvari 2026")["dates"] == []
    assert _sheet({"A1": "iktis farvari 2026",
                   "B1": "=DATEVALUE(A1)"}, "B1") == "#VALUE!"
    assert extract_entities("2026/15/08")["dates"] == []


def test_instant_chhoot_byaj_word_percent():
    from backend.instant_commands import parse_instant_command as p
    from backend.instant_commands import run_instant_command

    for ask, answer in (
            ("1000 par 10 percent chhoot kitni hogi", "100"),
            ("1000 ka 10 percent discount kitna hai", "100"),
            ("1000 rupees par 10% discount kitna padega",
             "900"),
            ("1000 par das percent chhoot", "900"),
            ("5000 par 12 percent byaj 1 saal ke liye "
             "kitna hoga", "600"),
            ("5000 rupees par 12 percent saalana byaj "
             "2 saal me kitna hoga", "1200"),
            ("das hazaar ka paanch percent kitna", "500"),
            ("das hazaar ka 5 percent kitna", "500"),
            ("ek lakh ka das percent", "10000"),
            ("500 rupaye me 18 percent GST jodkar kul "
             "kitna", "590"),
            ("500 me GST jodkar kul kitna hoga 18 percent "
             "par", "590")):
        result = asyncio.run(run_instant_command(
            None, user_id="1", text=ask))
        assert result["handled"] and answer in result["message"], (
            ask, result)
    # No rate / no period: never fabricated.
    assert p("1000 par chhoot kitni hogi") is None
    assert p("5000 par byaj kitna hoga") is None
    assert p("5000 par 12 percent byaj kitna hoga") is None


def test_instant_aur_jodo_and_time_units():
    from backend.instant_commands import parse_instant_command as p
    from backend.instant_commands import run_instant_command

    for ask, answer in (
            ("teen sau aur do sau jodo", "500"),
            ("300 aur 200 jodo", "500"),
            ("teen sau aur do sau ka yog kitna", "500"),
            ("ek hafte me kitne din hote hain", "7"),
            ("do hafte me kitne din", "14"),
            ("ek din me kitne ghante", "24"),
            ("ek saal me kitne mahine hote hain", "12")):
        result = asyncio.run(run_instant_command(
            None, user_id="1", text=ask))
        assert result["handled"] and answer in result["message"], (
            ask, result)
        assert "does not know the unit" not in result["message"]
    # Varying day counts still route onward.
    assert p("ek mahine me kitne din hote hain") is None
    # P51B96-B superseded the year half of this guard: "ek
    # saal me kitne din" is the standard 365-day convert
    # (see test_p51b96_b.py::test_convert_into_and_saal_din);
    # only the month, with no standard day count, routes on.
    assert p("ek saal me kitne din hote hain") == {
        "command": "convert", "explicit": True,
        "text": "1 year to day"}


def test_plain_llama_state():
    import inspect

    from backend import local_engines

    blob = inspect.getsource(local_engines.find_llama_binary)
    assert "set LLAMA_CPP_BINARY" not in blob
    assert "found on PATH" not in blob
    assert "on PATH;" not in blob
