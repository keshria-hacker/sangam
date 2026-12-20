"""P51 batch17 agent B: features depth, new defects.

Probed documents/Analyze/sheet/instant commands, Hindi/
Hinglish forms, plain no-engine states. Defects fixed:

- Slash month-name dates ("15/Aug/2026", "15/agast/2026",
  "15/अगस्त/2026") invisible in documents, categories in
  Analyze, #VALUE! in the sheet, while "15-Aug-2026"
  worked; "15 sept 2026" likewise categories in Analyze
  while "15 sep 2026" made a date line. Impossible dates
  still refuse.
- Instant percent change between two stated values
  ("500 se 600 kitne percent badha", "600 se 500 kitne
  percent kam hua" — the fall answers positive), a stated
  percent jodkar/ghata kar ("500 me 10 percent jodkar
  kitna", "500 me se 10 percent ghata kar kitna
  bachega"), ke-percent ("500 rupaye ke 20 percent kitne
  hue"), antar difference, ghata-kar subtraction, chhoot
  ke baad keemat / me-se forms, byaj with ka, darjan/
  dozen, and the baarah spelling. No-rate/no-period
  asks still route onward — never fabricated.
- Instant units: kilometre/metre and millilitre
  spellings, gram->kilo direction, word-amount minute/
  litre/kilometre ("ek minute me kitne second", "do
  litre me kitne millilitre") fell through while the
  digit/ml twins answered.
- Plain states: subscription-CLI and runtime-driver
  not-installed states named PATH/binary jargon.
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
    from backend.spreadsheet import (
        evaluate_workbook, normalize_workbook)

    wb = normalize_workbook({"sangam_sheet": 1, "active": 0,
                             "sheets": [{"name": "Sheet1",
                                         "cells": {
                                             k: {"v": v} for k, v
                                             in cells.items()}}]})
    return evaluate_workbook(wb)[0][ref]


def _ask(ask):
    from backend.instant_commands import run_instant_command

    return asyncio.run(run_instant_command(
        None, user_id="1", text=ask))


def test_slash_month_and_sept_dates():
    from backend.data_analysis import parse_csv, recommend_chart
    from backend.document_capability import extract_entities

    for text, iso in (("15/Aug/2026", "2026-08-15"),
                      ("15/agast/2026", "2026-08-15"),
                      ("15/अगस्त/2026", "2026-08-15"),
                      ("15 sept 2026", "2026-09-15"),
                      ("15/sept/2026", "2026-09-15")):
        assert extract_entities(text)["dates"] == [text], text
        assert str(_sheet({"A1": text, "B1": "=DATEVALUE(A1)"},
                          "B1")) == iso, text
        dataset = parse_csv(f"dt,amt\n{text},5\n{text},6\n")
        assert recommend_chart(dataset)["kind"] == "line", text
    # Impossible slash dates still refuse everywhere.
    assert extract_entities("31/Feb/2026")["dates"] == []
    assert _sheet({"A1": "31/Feb/2026",
                   "B1": "=DATEVALUE(A1)"}, "B1") == "#VALUE!"
    assert extract_entities("15/13/2026")["dates"] == []


def test_instant_percent_change_and_jod_ghata():
    from backend.instant_commands import (
        parse_instant_command as p)

    for ask, answer in (
            ("500 se 600 kitne percent badha", "20"),
            ("500 se 600 tak kitne percent ki badhotri hui",
             "20"),
            ("600 se 500 kitne percent kam hua", "16.6667"),
            ("500 me 10 percent jodkar kitna hoga", "550"),
            ("500 ka 10 percent badha kar kitna", "550"),
            ("500 me se 10 percent ghata kar kitna bachega",
             "450"),
            ("500 rupaye ke 20 percent kitne hue", "100"),
            ("das hazaar ke paanch percent kitne", "500")):
        result = _ask(ask)
        assert result["handled"] and answer in result["message"], (
            ask, result)
        assert "-16" not in result["message"]
    # No stated second value / no rate: never fabricated.
    assert p("500 se kitne percent badha") is None
    assert p("500 me percent jodkar kitna") is None


def test_instant_antar_ghata_chhoot_byaj_darjan():
    from backend.instant_commands import (
        parse_instant_command as p)

    for ask, answer in (
            ("500 aur 300 ka antar kitna hai", "200"),
            ("paanch sau aur teen sau me antar kitna", "200"),
            ("500 aur 300 ke beech antar kitna hai", "200"),
            ("500 me se 200 ghata kar kitna bacha", "300"),
            ("500 me se 200 kam karo kitna bacha", "300"),
            ("1000 par 10 percent chhoot ke baad keemat "
             "kitni hogi", "900"),
            ("500 rupaye me se 10 percent chhoot ke baad "
             "kitna dena padega", "450"),
            ("5000 ka 12 percent byaj ek saal me kitna",
             "600"),
            ("ek darjan me kitne hote hain", "12"),
            ("do darjan ande kitne hue", "24"),
            ("baarah guna aath kitna hota hai", "96")):
        result = _ask(ask)
        assert result["handled"] and answer in result["message"], (
            ask, result)
    assert p("5000 ka byaj kitna hoga") is None
    assert p("ram aur shyam ka antar kitna") is None


def test_instant_unit_spellings_and_direction():
    for ask, answer in (
            ("1 kilometre me kitne metre", "1,000"),
            ("1 km me kitne metre", "1,000"),
            ("500 gram me kitne kilo", "0.5"),
            ("500 gram kitna kilo hota hai", "0.5"),
            ("1 litre me kitne millilitre", "1,000"),
            ("ek minute me kitne seconds", "60"),
            ("do litre me kitne millilitre", "2,000"),
            ("teen kilometre me kitne metre", "3,000")):
        result = _ask(ask)
        assert result["handled"] and answer in result["message"], (
            ask, result)
        assert "does not know the unit" not in result["message"]


def test_plain_not_installed_states():
    import inspect

    from backend import subscription_clis
    from backend.agent_runtime import drivers

    assert "not on PATH" not in inspect.getsource(
        subscription_clis.ask_subscription_cli)
    note = drivers.detect_runtime("definitely-not-installed-xyz")
    assert note["available"] is False
    assert "PATH" not in note["note"]
    assert "Binary" not in note["note"]
