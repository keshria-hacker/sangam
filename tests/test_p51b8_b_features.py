"""P51 batch8 agent B: customer journeys, new defects.

Probed documents/analyze/code/research/automation/media/design/
voice/no-model plain states + Hindi. Held: Hindi export in all
formats, code-run plain errors, diagram Hindi lint, TTS no-engine
503 plain, research/automation lists. Defects fixed:

- Bengali/Tamil/Telugu/Kannada/Malayalam/Punjabi/Gujarati/Odia
  words fragmented in document scoring and sentences never split
  (only Devanagari was named), so synthesis cited the whole text.
- Sheet formulas silently SUMmed Indian-format cells
  ("1,00,000" / "₹1,000" / "1 lakh") to 0; "10%" was #VALUE!.
- Voice/image status leaked module/env jargon ("No module named
  'kokoro'", "set IMAGE_COMFYUI_URL").
- Hindi instant twins fell through / leaked the verb: note
  banao/नोट बनाओ, 5 jama 3, परसों/कल कौन सा दिन होगा, Hindi
  reminder "मुझे कल सुबह 7 बजे याद दिलाओ …".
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


def test_indic_scripts_score_and_split():
    from backend.document_capability import _words, synthesize_across_files

    cases = [
        ("বিড়াল সারাদিন ঘুমায়। কুকুর ঘেউ ঘেউ করে।", "বিড়াল",
         "বিড়াল সারাদিন ঘুমায়।"),
        ("பூனை நாள் முழுவதும் தூங்குகிறது. நாய் குரைக்கிறது.",
         "பூனை", "பூனை நாள் முழுவதும் தூங்குகிறது."),
        ("పిల్లి రోజంతా నిద్రపోతుంది. కుక్క మొరుగుతుంది.",
         "పిల్లి", "పిల్లి రోజంతా నిద్రపోతుంది."),
        ("ಬೆಕ್ಕು ದಿನವಿಡೀ ಮಲಗುತ್ತದೆ. ನಾಯಿ ಬೊಗಳುತ್ತದೆ.",
         "ಬೆಕ್ಕು", "ಬೆಕ್ಕು ದಿನವಿಡೀ ಮಲಗುತ್ತದೆ."),
        ("പൂച്ച ദിവസം മുഴുവൻ ഉറങ്ങുന്നു. നായ കുരയ്ക്കുന്നു.",
         "പൂച്ച", "പൂച്ച ദിവസം മുഴുവൻ ഉറങ്ങുന്നു."),
        ("ਬਿੱਲੀ ਸਾਰਾ ਦਿਨ ਸੌਂਦੀ ਹੈ। ਕੁੱਤਾ ਭੌਂਕਦਾ ਹੈ।",
         "ਬਿੱਲੀ", "ਬਿੱਲੀ ਸਾਰਾ ਦਿਨ ਸੌਂਦੀ ਹੈ।"),
        ("બિલાડી આખો દિવસ સૂવે છે. કૂતરો ભસે છે.",
         "બિલાડી", "બિલાડી આખો દિવસ સૂવે છે."),
        ("ବିଲେଇ ସାରାଦିନ ଶୁଏ। କୁକୁର ଭୁକେ।",
         "ବିଲେଇ", "ବିଲେଇ ସାରାଦିନ ଶୁଏ।"),
    ]
    for text, word, sentence in cases:
        assert word in _words(text), text
        out = synthesize_across_files(
            [{"name": "a", "text": text}], word + " ?")
        assert out["answer"] == sentence, text
    # Hindi + English held.
    assert _words("बिल्ली क्या करती है?") == ["बिल्ली", "क्या",
                                             "करती", "है"]
    assert _words("don't stop") == ["don't", "stop"]


def test_sheet_formulas_read_indian_numbers():
    from backend.spreadsheet import evaluate_workbook, normalize_workbook

    def val(cells, ref):
        wb = normalize_workbook({"sangam_sheet": 1, "active": 0,
                                 "sheets": [{"name": "Sheet1", "cells": {
                                     k: {"v": v}
                                     for k, v in cells.items()}}]})
        return evaluate_workbook(wb)[0][ref]

    assert val({"A1": "1,00,000", "A2": "2,50,000",
                "A3": "=SUM(A1:A2)"}, "A3") == 350000
    assert val({"A1": "₹1,000", "A2": "₹2,000",
                "A3": "=SUM(A1:A2)"}, "A3") == 3000
    assert val({"A1": "1 lakh", "A2": "2 lakh",
                "A3": "=SUM(A1:A2)"}, "A3") == 300000
    assert val({"A1": "10%", "A2": "=A1*1000"}, "A2") == 100
    assert val({"A1": "₹1,000", "A2": "=COUNT(A1:A1)"}, "A2") == 1
    assert val({"A1": "(500)", "A2": "=A1+1000"}, "A2") == 500
    # Plain words still never count; cell text is unchanged.
    assert val({"A1": "hello", "A2": "5",
                "A3": "=SUM(A1:A2)"}, "A3") == 5
    assert val({"A1": "₹1,000"}, "A1") == "₹1,000"


def test_voice_image_status_plain(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (Base, _register_models, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b8b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    client = TestClient(create_app(), raise_server_exceptions=False)
    r = client.post("/api/auth/register", json={
        "username": "p51b8b_user", "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    for url in ("/api/voice/status", "/api/image/status"):
        r = client.get(url, headers=headers)
        assert r.status_code == 200, r.text
        for engine in r.json()["engines"]:
            detail = engine["detail"]
            assert "No module named" not in detail, detail
            assert "_URL" not in detail and "_BASE" not in detail, detail
            if not engine["available"] and detail:
                assert "settings" in detail.lower() \
                    or "another" in detail.lower() \
                    or "setup" in detail.lower(), detail


def test_hindi_instant_twins():
    from backend.instant_commands import parse_instant_command as p

    assert p("note banao doodh kharidna hai") == {
        "command": "note", "text": "doodh kharidna hai"}
    assert p("नोट बनाओ: दूध खरीदना है") == {
        "command": "note", "text": "दूध खरीदना है"}
    assert p("note banao") is None
    assert p("5 jama 3") == {"command": "calculate",
                             "expression": "5+3"}
    assert p("परसों कौन सा दिन होगा") == {
        "command": "date", "offset_days": 2}
    assert p("कल कौन सा दिन होगा") == {
        "command": "date", "offset_days": 1}
    rem = p("मुझे कल सुबह 7 बजे याद दिलाओ पानी पीना है")
    assert rem["command"] == "reminder"
    assert rem["title"] == "पानी पीना है"
    assert rem["due"] == {"kind": "day_at", "day": "tomorrow",
                          "hour": 7, "minute": 0}
    rem = p("परसों शाम ५ बजे याद दिलाओ मीटिंग है")
    assert rem["due"] == {"kind": "in_days_at", "days": 2,
                          "hour": 17, "minute": 0}
    assert p("मुझे कल सुबह 7 बजे याद दिलाओ") is None
