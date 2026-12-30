"""P51 batch15 agent B: features depth, new defects.

Probed documents/Analyze/sheet/instant commands, Hindi/
Hinglish forms, plain no-engine states. Defects fixed:

- Fraction percent ("sade teen percent", "dedh percent",
  "साढ़े तीन प्रतिशत") extracted as nothing / the contained
  smaller "teen percent", #VALUE! in the sheet.
- Paune before a bare scale ("paune sau rupaye" = 75,
  "paune lakh", "पौने सौ रुपये") invisible / read larger,
  typed text / #VALUE!, instant ask fell through, while
  the sava twin counted everywhere.
- Parts joined by and/aur/और ("five hundred and fifty
  rupees", "one lakh and fifty thousand rupees", "paanch
  sau aur pachaas rupaye", "1 lakh and 50 thousand
  rupees") split / kept only the smaller part.
- Rupee+paise in words ("paanch rupaye pachaas paise",
  "five rupees fifty paise", "500 rupees and 50 paise")
  split in documents, typed text / #VALUE!.
- Currency-prefix scales ("₹1.5 hazaar", "Rs 2 thousand")
  truncated to a smaller amount / #VALUE!.
- Fraction amount closed by only/मात्र also reported the
  contained smaller reading beside it.
- Ordinal Hindi/Hinglish dates ("15th agast 2026")
  extracted as nothing while Analyze/the sheet read them.
- Instant twins: scale-to-scale ("1 lakh me kitne
  hazaar" — the converter answered a bogus unknown-unit
  "me" refusal), "das me se teen gaya", "200 ka chautha
  hissa", "teen ka varg", GST-inclusive Hinglish.
- Plain states: authenticator verify, backup, pack
  updates and MLX named raw environment variables.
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


def test_fraction_percent_and_paune_scale():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text in ("sade teen percent", "dedh percent",
                 "aadha percent", "paune do percent",
                 "साढ़े तीन प्रतिशत", "डेढ़ प्रतिशत"):
        assert extract_entities(text)["percentages"] == [text], text
    # The contained smaller rate never appears.
    assert "teen percent" not in extract_entities(
        "sade teen percent")["percentages"]
    for text, value in (("sade teen percent", 1.035),
                        ("dedh percent", 1.015),
                        ("paune do percent", 1.0175)):
        assert _sheet({"A1": text, "B1": "=A1+1"}, "B1") == value

    for text in ("paune sau rupaye", "paune lakh rupaye",
                 "पौने सौ रुपये", "paune hazaar rupaye"):
        assert extract_entities(text)["money"] == [text], text
    dataset = parse_csv(
        "n,amt\nA,paune sau rupaye\nB,paune lakh\nC,पौने सौ रुपये\n")
    assert [row["amt"] for row in dataset.rows] == [
        75.0, 75000.0, 75.0]
    assert _sheet({"A1": "paune sau rupaye", "B1": "=A1+1"},
                  "B1") == 76.0
    # Sava twin and plain quantities unchanged.
    assert extract_entities("sava sau rupaye")["money"] == [
        "sava sau rupaye"]
    assert extract_entities("five hundred people")["money"] == []


def test_and_joined_and_word_paise_amounts():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text in ("five hundred and fifty rupees",
                 "one lakh and fifty thousand rupees",
                 "two thousand and twenty six rupees",
                 "paanch sau aur pachaas rupaye",
                 "पाँच सौ और पचास रुपये",
                 "1 lakh and 50 thousand rupees",
                 "paanch rupaye pachaas paise",
                 "पाँच रुपये पचास पैसे",
                 "five rupees fifty paise",
                 "500 rupees and 50 paise",
                 "five hundred rupees fifty paise"):
        assert extract_entities(text)["money"] == [text], text
    # A plain quantity and separately listed amounts stay so.
    assert extract_entities(
        "five hundred and fifty people")["money"] == []
    assert extract_entities(
        "5 lakh and 50 hazaar alag")["money"] == [
        "5 lakh", "50 hazaar"]

    dataset = parse_csv(
        "n,amt\nA,five hundred and fifty rupees\n"
        "B,one lakh and fifty thousand rupees\n"
        "C,paanch rupaye pachaas paise\n"
        "D,500 rupees and 50 paise\n")
    assert [row["amt"] for row in dataset.rows] == [
        550.0, 150000.0, 5.5, 500.5]
    assert _sheet(
        {"A1": "five hundred and fifty rupees", "B1": "=A1+1"},
        "B1") == 551.0
    assert _sheet(
        {"A1": "paanch rupaye pachaas paise", "B1": "=A1+1"},
        "B1") == 6.5


def test_currency_prefix_scale_fraction_only_ordinal_date():
    from backend.data_analysis import parse_csv
    from backend.document_capability import extract_entities

    for text in ("₹1.5 hazaar", "Rs 2 thousand",
                 "₹2 thousand rupees",
                 "sade teen lakh rupaye only",
                 "साढ़े तीन लाख रुपये मात्र",
                 "dedh lakh rupaye only"):
        assert extract_entities(text)["money"] == [text], text
    dataset = parse_csv("n,amt\nA,Rs 2 thousand\nB,₹1.5 hazaar\n")
    assert [row["amt"] for row in dataset.rows] == [2000.0, 1500.0]
    assert _sheet({"A1": "Rs 2 thousand", "B1": "=A1+1"},
                  "B1") == 2001.0

    for text in ("15th agast 2026", "15th अगस्त 2026",
                 "agast 15th 2026"):
        assert extract_entities(text)["dates"] == [text], text
    # Impossible dates still refuse.
    assert extract_entities("31st sitambar 2026")["dates"] == []


def test_instant_twins():
    from backend.instant_commands import parse_instant_command as p
    from backend.instant_commands import run_instant_command

    assert p("1180 rupaye me 18 percent GST kitna hai") == {
        "command": "gst_reverse", "rate": 18.0, "amount": 1180.0}
    for ask, answer in (
            ("paune sau kitna hota hai", "75"),
            ("paune lakh kitna hota hai", "75000"),
            ("1 lakh me kitne hazaar hote hain", "100"),
            ("ek lakh me kitne hazaar hote hain", "100"),
            ("1 crore me kitne lakh", "100"),
            ("10 lakh me kitne crore hote hain", "0.1"),
            ("das me se teen gaya kitna bacha", "7"),
            ("200 ka chautha hissa kitna hai", "50"),
            ("teen ka varg kitna hota hai", "9"),
            ("1180 rupaye GST sahit hai 18 percent par "
             "asal keemat kitni", "180")):
        result = asyncio.run(run_instant_command(
            None, user_id="1", text=ask))
        assert result["handled"] and answer in result["message"], (
            ask, result)
    # No-rate GST still never fabricated.
    assert p("1180 rupaye me GST kitna hai") is None


def test_plain_no_engine_states():
    import inspect

    from backend import backup_jobs, local_engines, pack_updates
    from backend.api_routes import account_security_routes

    blob = "\n".join(
        inspect.getsource(module)
        for module in (account_security_routes, backup_jobs,
                       pack_updates, local_engines))
    assert "MASTER_KEY changed" not in blob
    assert "non-SQLite DATABASE_URL" not in blob
    assert "set SANGAM_PACK_FEED_URL" not in blob
    assert "set MLX_BASE_URL" not in blob
