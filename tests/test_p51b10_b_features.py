"""P51 batch10 agent B: features depth, new defects.

Probed documents/office/Hindi, analyze, research, automation,
media/design/voice plain no-engine states and instant commands
end to end. Held: Hindi research job + plan, Hindi automation
create, voice TTS/status plain, office exports in Hindi
(docx/xlsx/pdf/pptx/odt/html/md/txt/csv), summarize/compare.
Defects fixed:

- Hindi fraction amounts ("डेढ़ लाख रुपये", "ढाई हजार",
  "सवा लाख", "पौने दो लाख", "साढ़े तीन हजार", "आधा लाख")
  extracted as nothing in documents — and "पौने दो लाख रुपये"
  extracted as "दो लाख रुपये", a larger amount than stated —
  typed text in Analyze and #VALUE! in sheet formulas, while
  "1.5 lakh" worked everywhere. The invoice form "500/-"
  likewise extracted as nothing.
- Bank "500 Dr" / "1,000 Cr" typed text in Analyze and
  #VALUE! in the sheet. Dr/Cr is the balance sign (debit
  negative, credit positive), stated in Analyze assumptions;
  never a crore multiplier.
- Month-name dates ("15-Aug-2026", "Aug 15, 2026",
  "15 अगस्त 2026") were #VALUE! in sheet YEAR/DATEVALUE and
  charted as categories in Analyze.
- Image no-engine 503 still named the env var
  (IMAGE_OPENAI_API_KEY); doctor voice remediation spoke env
  vars/pip; the Jupyter note likewise. Plain Settings next
  steps now.
- HTML export of a Hindi document declared lang="en".
- Instant twins: "paanch jama teen", "do aur teen kitna hota
  hai" / "दो और तीन कितना होता है", "dedh lakh kitna hota
  hai" / "ढाई लाख कितना होता है" / "sava lakh matlab kitna",
  "2 kilo me kitne gram", "5 feet me kitne inch", "2 ghante
  me kitne second", "1 hafte me kitne din", "1 saal me kitne
  mahine" (+ Hindi-script twins) fell through.
- "reminder lagao/banao kal subah 7 baje dawai leni hai"
  saved a due-less reminder titled with the whole phrase;
  "kal subah 7 baje dawai yaad dilana" and "रिमाइंडर लगाओ कल
  सुबह 7 बजे दवाई" fell through.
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


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base, _register_models, get_engine,
        reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b10b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    return TestClient(create_app())


def _auth(client, username="p51b10b_user"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _sheet(cells, ref):
    from backend.spreadsheet import (
        evaluate_workbook, normalize_workbook)

    wb = normalize_workbook({"sangam_sheet": 1, "active": 0,
                             "sheets": [{"name": "Sheet1",
                                         "cells": {
                                             k: {"v": v} for k, v
                                             in cells.items()}}]})
    return evaluate_workbook(wb)[0][ref]


def test_hindi_fraction_amounts_everywhere():
    from backend.data_analysis import compute_stats, parse_csv
    from backend.document_capability import (
        extract_entities, extract_structured)

    for text, expected in [
            ("बजट डेढ़ लाख रुपये है।", "डेढ़ लाख रुपये"),
            ("बजट ढाई हजार रुपये है।", "ढाई हजार रुपये"),
            ("सवा लाख रुपये दिए।", "सवा लाख रुपये"),
            ("सवा दो लाख रुपये दिए।", "सवा दो लाख रुपये"),
            ("पौने दो लाख रुपये।", "पौने दो लाख रुपये"),
            ("साढ़े तीन हजार रुपये।", "साढ़े तीन हजार रुपये"),
            ("आधा लाख रुपये।", "आधा लाख रुपये"),
            ("500/- रुपये।", "500/- रुपये"),
            ("रुपये 500/- दिए।", "रुपये 500/-"),
            ("कीमत 1,00,000/- है।", "1,00,000/-")]:
        assert expected in extract_entities(text)["money"], text
    # The contained smaller reading never appears alongside.
    money = extract_entities("पौने दो लाख रुपये।")["money"]
    assert "दो लाख रुपये" not in money
    structured = extract_structured(
        "बजट पौने दो लाख रुपये है।",
        {"fields": [{"name": "budget", "type": "money",
                     "label": "बजट"}]})
    assert structured["fields"]["budget"] == "पौने दो लाख रुपये"

    ds = parse_csv("नाम,राशि\nराम,डेढ़ लाख\nश्याम,ढाई लाख\n"
                   "गीता,paune do lakh\n")
    assert ds.column_kind("राशि") == "numeric"
    assert compute_stats(ds)["columns"]["राशि"]["sum"] == 575000

    assert _sheet({"A1": "डेढ़ लाख", "A2": "=A1+1"}, "A2") \
        == 150001
    assert _sheet({"A1": "paune do lakh",
                   "A2": "=SUM(A1:A1)"}, "A2") == 175000
    assert _sheet({"A1": "सवा दो लाख", "A2": "=A1/100000"},
                  "A2") == 2.25
    # Plain words still never count as numbers.
    assert _sheet({"A1": "राम", "A2": "5",
                   "A3": "=SUM(A1:A2)"}, "A3") == 5


def test_bank_dr_cr_signing():
    from backend.data_analysis import compute_stats, parse_csv

    ds = parse_csv('नाम,राशि\nराम,500 Dr\nश्याम,"1,000 Cr"\n')
    assert ds.column_kind("राशि") == "numeric"
    assert ds.rows[0]["राशि"] == -500
    assert ds.rows[1]["राशि"] == 1000
    assert compute_stats(ds)["columns"]["राशि"]["sum"] == 500
    assert any("Dr (debit) negative" in note
               for note in ds.assumptions)
    # "500 cr" is credit 500, never 500 crore; "-2 crore"
    # keeps its sign.
    assert parse_csv("a\n500 cr\n").rows[0]["a"] == 500
    assert parse_csv("a\n-2 crore\n").rows[0]["a"] == -20000000

    assert _sheet({"A1": "500 Dr", "A2": "=A1+100"}, "A2") == -400
    assert _sheet({"A1": "1,000 Cr", "A2": "=A1+100"},
                  "A2") == 1100


def test_month_name_dates():
    from backend.data_analysis import parse_csv, recommend_chart

    assert _sheet({"A1": "15 अगस्त 2026",
                   "A2": "=YEAR(A1)"}, "A2") == 2026
    assert _sheet({"A1": "15-Aug-2026",
                   "A2": "=MONTH(A1)"}, "A2") == 8
    assert _sheet({"A1": "Aug 15, 2026",
                   "A2": "=DAY(A1)"}, "A2") == 15
    assert str(_sheet({"A1": '=DATEVALUE("15 अगस्त 2026")'},
                      "A1")) == "2026-08-15"
    # Impossible month-name dates are never guessed.
    assert _sheet({"A1": "31-Feb-2026",
                   "A2": "=YEAR(A1)"}, "A2") == "#VALUE!"

    for csv in ("date,amount\n15-Aug-2026,100\n01-Jan-2026,200\n",
                "तारीख,राशि\n15 अगस्त 2026,100\n"
                "1 जनवरी 2026,200\n"):
        chart = recommend_chart(parse_csv(csv))
        assert chart["kind"] == "line", csv
        # Plotted in date order, not sheet order.
        assert chart["chart"]["rows"][0]["value"] == 200


def test_plain_no_engine_states_and_html_lang(tmp_path,
                                              monkeypatch):
    from backend.doctor import _ENGINE_REMEDIATION
    from backend.document_export import export_document

    for text in _ENGINE_REMEDIATION.values():
        assert "_URL" not in text and "_KEY" not in text, text
        assert "pip" not in text, text
        assert "Voice settings" in text, text

    hindi = export_document(
        "मेरी रिपोर्ट", "# शीर्षक\n\nराम घर गया। श्याम स्कूल गया।",
        "document", "html").data
    assert b'lang="hi"' in hindi
    english = export_document(
        "Report", "# Title\n\nRam went home.",
        "document", "html").data
    assert b'lang="en"' in english

    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    image = client.post("/api/image/generate", headers=headers,
                        json={"prompt": "एक बिल्ली की तस्वीर"})
    assert image.status_code == 503, image.text
    assert "IMAGE_OPENAI_API_KEY" not in image.text
    assert "nothing was made" in image.text
    assert "Image settings" in image.text

    # Held journeys: Hindi automation create + Hindi research.
    automation = client.post("/api/automations", headers=headers,
                             json={
                                 "name": "रोज़ याद दिलाओ",
                                 "trigger": "daily@09:00",
                                 "action": "chat",
                                 "config": {
                                     "message": "पानी पियो"}})
    assert automation.status_code == 201, automation.text
    research = client.post(
        "/api/research/jobs", headers=headers,
        json={"question": "भारत में सौर ऊर्जा का भविष्य क्या है?"})
    assert research.status_code == 201, research.text
    assert any("प्रमाण" in query
               for query in research.json()["plan"])


def test_instant_twins():
    from backend.instant_commands import (
        parse_instant_command as p)

    assert p("paanch jama teen") == {
        "command": "calculate", "expression": "5+3"}
    assert p("do aur teen kitna hota hai") == {
        "command": "calculate", "expression": "2+3"}
    assert p("दो और तीन कितना होता है") == {
        "command": "calculate", "expression": "2+3"}
    assert p("ram aur shyam") is None
    assert p("dedh lakh kitna hota hai") == {
        "command": "indian_scale", "value": 1.5,
        "word": "lakh", "scale": 100000}
    assert p("ढाई लाख कितना होता है") == {
        "command": "indian_scale", "value": 2.5,
        "word": "lakh", "scale": 100000}
    assert p("sava lakh matlab kitna") == {
        "command": "indian_scale", "value": 1.25,
        "word": "lakh", "scale": 100000}
    assert p("paune do lakh kitna hota hai") == {
        "command": "indian_scale", "value": 1.75,
        "word": "lakh", "scale": 100000}
    assert p("2 kilo me kitne gram") == {
        "command": "convert", "explicit": True,
        "text": "2 kg to gram"}
    assert p("5 feet me kitne inch") == {
        "command": "convert", "explicit": True,
        "text": "5 feet to inch"}
    assert p("2 ghante me kitne second") == {
        "command": "convert", "explicit": True,
        "text": "2 hour to second"}
    assert p("1 hafte me kitne din") == {
        "command": "convert", "explicit": True,
        "text": "1 week to day"}
    assert p("1 saal me kitne mahine") == {
        "command": "calculate", "expression": "(1)*(12)"}
    assert p("1 साल में कितने महीने होते हैं") == {
        "command": "calculate", "expression": "(1)*(12)"}
    assert p("2 घंटे में कितने सेकंड होते हैं") == {
        "command": "calculate", "expression": "(2)*(3600)"}

    for ask in ("reminder lagao kal subah 7 baje dawai leni hai",
                "reminder banao kal subah 7 baje dawai leni hai",
                "kal subah 7 baje dawai leni hai yaad dilana",
                "रिमाइंडर लगाओ कल सुबह 7 बजे दवाई लेनी है"):
        rem = p(ask)
        assert rem["command"] == "reminder", ask
        assert rem["due"] == {"kind": "day_at", "day": "tomorrow",
                              "hour": 7, "minute": 0}, ask
        assert "lagao" not in rem["title"], ask
        assert "banao" not in rem["title"], ask
    rem = p("reminder lagao dawai leni hai")
    assert rem["title"] == "dawai leni hai"
    assert rem["due"] == {"kind": "none"}
