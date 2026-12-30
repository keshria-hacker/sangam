"""P51 batch13 agent B: features depth, new defects.

Probed documents/analyze/sheet/research/automation/media/
design/voice, Hindi/Hinglish, plain no-engine states.
Defects fixed:

- Non-round word numbers (पच्चीस / pachchis / twenty five
  lakh) invisible in documents/Analyze/sheet, and documents
  extracted the contained "five lakh" — a smaller amount
  than stated.
- Hinglish month dates ("15 janvari 2026"), lowercase
  English months and Hindi dash dates ("15-जनवरी-2026")
  extracted/charted/#VALUE! inconsistently.
- Percent in words ("ten percent", "das percent",
  "10 pratishat") invisible in documents, #VALUE! in sheet
  while "10%" read 0.1. Analyze percent stays text by the
  recorded design.
- Invoice only/मात्र form ("Rupees Five Hundred Only",
  "500 rupees only", "पाँच सौ रुपये मात्र") invisible/typed
  text/#VALUE!.
- Instant twins: GST/discount spoken tails, compound
  units, kal/aaj-se-N-din tarikh, named-date weekday,
  pachchis/twenty-five lakh scale; general date offset was
  labelled "Today is <that date>".
- Plain no-engine states leaked env vars / raw URLs / raw
  exception text / pip instructions from image, voice,
  web-search, scanned-PDF and notebook engines.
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


def test_nonround_word_numbers_everywhere():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text, expected in [
            ("पच्चीस लाख रुपये diye", "पच्चीस लाख रुपये"),
            ("pachchis lakh budget", "pachchis lakh"),
            ("twenty five lakh rupees", "twenty five lakh rupees"),
            ("twenty-five lakh", "twenty-five lakh"),
            ("इक्कीस हजार", "इक्कीस हजार")]:
        money = extract_entities(text)["money"]
        assert expected in money, text
        # The contained smaller reading never appears.
        assert "five lakh" not in money
        assert "five lakh rupees" not in money
    # Plain quantities still never count.
    assert extract_entities("twenty five people")["money"] == []
    assert extract_entities("pachchis log aaye")["money"] == []

    dataset = parse_csv(
        "n,amt\nA,pachchis lakh\nB,पच्चीस लाख\n"
        "C,twenty five lakh\nD,five rupees\n")
    assert [row["amt"] for row in dataset.rows] == [
        2500000.0, 2500000.0, 2500000.0, 5.0]
    assert _sheet({"A1": "pachchis lakh", "B1": "=A1+1"},
                  "B1") == 2500001.0
    assert _sheet({"A1": "twenty five lakh", "B1": "=A1+1"},
                  "B1") == 2500001.0


def test_hinglish_and_lowercase_month_dates():
    from backend.data_analysis import parse_csv, recommend_chart
    from backend.document_capability import extract_entities

    for text in ("15 janvari 2026", "15 sitambar 2026",
                 "15 january 2026", "january 15, 2026",
                 "15-जनवरी-2026", "15-janvari-2026"):
        assert text in extract_entities(text)["dates"], text
    # Impossible dates still refuse.
    assert extract_entities("31 farvari 2026")["dates"] == []
    assert extract_entities("31 janvari 2026")["dates"] == [
        "31 janvari 2026"]

    chart = recommend_chart(parse_csv(
        "date,sales\n16 janvari 2026,200\n15 janvari 2026,100\n"))
    assert chart["kind"] == "line"
    assert [r["label"] for r in chart["chart"]["rows"]] == [
        "15 janvari 2026", "16 janvari 2026"]
    assert _sheet({"A1": "15 janvari 2026", "B1": "=YEAR(A1)"},
                  "B1") == 2026
    assert _sheet({"A1": "31 farvari 2026", "B1": "=YEAR(A1)"},
                  "B1") == "#VALUE!"


def test_percent_words_and_invoice_only():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text in ("ten percent chhoot", "das percent",
                 "10 pratishat", "das pratishat",
                 "twenty five percent", "पच्चीस प्रतिशत"):
        assert extract_entities(text)["percentages"], text
    for cell in ("10 percent", "das percent", "10 pratishat",
                 "ten percent"):
        assert _sheet({"A1": cell, "B1": "=A1+1"}, "B1") == 1.1, cell
    # Analyze percent columns stay text by recorded design.
    plain = parse_csv("n,amt\nA,10 percent\nB,20 percent\n")
    assert plain.columns[1].kind == "text"

    assert "Rupees Five Hundred Only" in extract_entities(
        "Rupees Five Hundred Only")["money"]
    assert "500 rupees only" in extract_entities(
        "500 rupees only")["money"]
    assert "पाँच सौ रुपये मात्र" in extract_entities(
        "पाँच सौ रुपये मात्र")["money"]
    dataset = parse_csv(
        "n,amt\nA,500 rupees only\nB,Rupees Six Hundred Only\n"
        "C,पाँच सौ रुपये मात्र\n")
    assert [row["amt"] for row in dataset.rows] == [
        500.0, 600.0, 500.0]
    assert _sheet({"A1": "Rupees Five Hundred Only",
                   "B1": "=A1+1"}, "B1") == 501.0


def test_instant_twins():
    from backend.instant_commands import parse_instant_command as p
    from backend.instant_commands import run_instant_command

    assert p("1000 par 18 percent GST kitna lagega") == {
        "command": "gst_calc", "rate": 18.0, "amount": 1000.0}
    assert p("kal kaun si tarikh hai") == {
        "command": "date", "offset_days": 1}
    assert p("aaj se 10 din baad kaun si tarikh hogi") == {
        "command": "date", "offset_days": 10}
    assert p("15 janvari 2026 ko kaun sa din hai") == {
        "command": "weekday", "date": "2026-01-15"}
    assert p("31 farvari 2026 ko kaun sa din hai") is None
    assert p("pachchis lakh kitna hota hai")["value"] == 25.0
    assert p("twenty five lakh kitna hota hai")["value"] == 25.0
    for ask, answer in (
            ("500 par 20 percent chhoot ke baad kitna", "400"),
            ("100 rupaye me 10 percent discount ke baad "
             "kitna dena hoga", "90"),
            ("1 ghanta 30 minute kitne minute hote hain", "90"),
            ("2 kilo 500 gram kitne gram", "2500"),
            ("15 janvari 2026 ko kaun sa din hai", "Thursday")):
        result = asyncio.run(run_instant_command(
            None, user_id="1", text=ask))
        assert result["handled"] and answer in result["message"], (
            ask, result)
    result = asyncio.run(run_instant_command(
        None, user_id="1",
        text="aaj se 10 din baad kaun si tarikh hogi"))
    assert "10 days from today is" in result["message"]
    assert "Today is" not in result["message"]


def test_plain_no_engine_states():
    import inspect

    from backend import document, jupyter_engine, websearch
    from backend.image_gen import engines as image_engines
    from backend.voice import engines as voice_engines

    blob = "\n".join(
        line for module in (
            image_engines, voice_engines, websearch, document,
            jupyter_engine)
        for line in inspect.getsource(module).splitlines()
        if not line.strip().startswith("#"))
    # Customer-facing strings only: settings attribute reads
    # are code, not messages, so check the message shapes.
    for jargon in ("set IMAGE_OPENAI_API_KEY",
                   "set IMAGE_A1111_URL", "set IMAGE_COMFYUI_URL",
                   "VOICE_OPENAI_BASE_URL not configured",
                   "SEARXNG_BASE_URL is not configured",
                   "set WEB_SEARCH_PROVIDER",
                   "pip install pdf2image",
                   "set JUPYTER_BASE_URL",
                   "did not answer ({exc})",
                   "search failed at {base}"):
        assert jargon not in blob, jargon
