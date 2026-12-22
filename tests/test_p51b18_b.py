"""P51 batch18 agent B: features depth + customer journey.

Probed documents/Analyze/sheet/instant/plain states and the
end-to-end journey welcome -> account -> chat (instant) ->
document/Analyze -> automation -> media plain state.
Defects fixed:

- Month-first dash dates ("Aug-15-2026", "agast-15-2026",
  "अगस्त-15-2026") and ISO dot dates ("2026.08.15") were
  invisible in documents, categories in Analyze and #VALUE!
  in the sheet, while day-first twins worked everywhere.
  Impossible dates still refuse.
- Sheet VALUE("₹500") / VALUE("1,00,000") / VALUE("(500)")
  was #VALUE! while A1+1 and SUM over the same cell read
  the money fine.
- Instant school-maths Hindi twins fell through while the
  English forms answered: vargmul spelling, ghan (cube),
  bhag/shesh, reversed LCM/HCF, prime hai kya, sam/visham,
  sabse bada/chhota list, space-list ausat, factorial
  kitna tail, ki power, barabar baantna among doston, and
  "me kitne" unit asks with or without the hote-hain tail.
  Look-alikes / divide-by-zero still route onward.
- Automation trigger "daily 07:00" / "daily at 7:00" (how
  a person writes it) was refused while "daily@07:00"
  worked.
- Image generate with a blank prompt on a no-engine
  Sangam was told to set up an engine first; the prompt
  is the first thing to fix.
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


def test_month_first_dash_and_iso_dot_dates():
    from backend.data_analysis import parse_csv, recommend_chart
    from backend.document_capability import extract_entities

    for text in ("Aug-15-2026", "August-15-2026",
                 "agast-15-2026", "अगस्त-15-2026",
                 "2026.08.15", "2026.8.15"):
        assert extract_entities(text)["dates"] == [text], text
        assert str(_sheet({"A1": text, "B1": "=DATEVALUE(A1)"},
                          "B1")) == "2026-08-15", text
        dataset = parse_csv(f'dt,amt\n"{text}",5\n"{text}",6\n')
        assert recommend_chart(dataset)["kind"] == "line", text
    # Impossible dates still refuse everywhere.
    assert extract_entities("Feb-31-2026")["dates"] == []
    assert extract_entities("2026.02.31")["dates"] == []
    assert _sheet({"A1": "Feb-31-2026",
                   "B1": "=DATEVALUE(A1)"}, "B1") == "#VALUE!"


def test_sheet_value_reads_indian_money_text():
    for text, value in (("₹500", 500), ("Rs. 500", 500),
                        ("500 rupees", 500),
                        ("1,00,000", 100000),
                        ("1.5 lakh", 150000),
                        ("(500)", -500), ("500 Dr", -500)):
        assert _sheet({"A1": text, "B1": "=VALUE(A1)"},
                      "B1") == value, text
    assert _sheet({"A1": "hello", "B1": "=VALUE(A1)"},
                  "B1") == "#VALUE!"


def test_instant_school_maths_hindi_twins():
    from backend.instant_commands import (
        parse_instant_command as p)

    for ask, answer in (
            ("16 ka vargmul kitna", "4"),
            ("5 ka ghan kitna hai", "125"),
            ("500 ko 5 se bhag do kitna aayega", "100"),
            ("17 ko 5 se bhag dene par shesh kitna bachega",
             "2"),
            ("12 aur 18 ka LCM kitna hai", "36"),
            ("12 aur 18 ka HCF kitna hai", "6"),
            ("7 prime number hai kya", "Yes"),
            ("8 sam sankhya hai kya", "Yes"),
            ("7 visham hai kya", "Yes"),
            ("9 sam hai kya", "No"),
            ("10 50 30 me sabse bada kaun sa hai", "50"),
            ("10 50 30 me sabse chhota kitna hai", "10"),
            ("100 200 300 ka ausat kitna hai", "200"),
            ("5 factorial kitna hota hai", "120"),
            ("2 ki power 10 kitna hota hai", "1024"),
            ("1200 rupaye 3 doston me barabar baantna hai "
             "har ek kitna dega", "400"),
            ("1 inch me kitne cm hote hain", "2.54"),
            ("1 kg me kitne pound", "2.205"),
            ("1 mile me kitne km", "1.609"),
            ("1 tola me kitne gram", "11.66")):
        result = _ask(ask)
        assert result["handled"] and answer in result["message"], (
            ask, result)
    # Look-alikes and divide-by-zero never fabricate.
    for ask in ("ram aur shyam ka lcm kitna hai",
                "500 ko 0 se bhag do",
                "sabse bada dost kaun hai",
                "7 samudra hai kya",
                "prime minister hai kya",
                "5 factorial essay likho"):
        assert p(ask) is None, ask


def test_automation_natural_day_trigger():
    from datetime import UTC, datetime

    from backend.automations import parse_schedule, validate_automation

    now = datetime(2026, 12, 20, 0, 0, tzinfo=UTC)
    for trigger in ("daily 07:00", "daily at 7:00",
                    "weekdays 9:30", "daily@07:00"):
        assert validate_automation(trigger, "chat") is None, trigger
        assert parse_schedule(trigger, now) is not None, trigger
    assert parse_schedule("daily 07:00", now).hour == 7
    assert validate_automation("daily 25:00", "chat") is not None
    assert validate_automation("daily whenever", "chat") is not None


def test_customer_journey_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base, _register_models, get_engine,
        reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b18b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    client = TestClient(create_app(), raise_server_exceptions=False)

    # Welcome + account: plain states, no jargon leaks.
    assert client.get("/").status_code == 200
    weak = client.post("/api/auth/register", json={
        "username": "journey18b", "password": "123"})
    assert weak.status_code == 422
    created = client.post("/api/auth/register", json={
        "username": "journey18b", "password": "StrongPass123!"})
    assert created.status_code in (200, 201), created.text
    dup = client.post("/api/auth/register", json={
        "username": "journey18b", "password": "StrongPass123!"})
    assert "already exists" in dup.text
    wrong = client.post("/api/auth/login", json={
        "username": "journey18b", "password": "WrongPass123!"})
    assert wrong.status_code == 401
    login = client.post("/api/auth/login", json={
        "username": "journey18b", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    client.cookies.clear()

    # Chat: instant answer, no model needed.
    chat = client.post("/api/voice/instant-command",
                       headers=headers,
                       json={"text": "16 ka vargmul kitna"})
    assert chat.status_code == 200 and chat.json()["handled"]
    assert "4" in chat.json()["message"]

    # Document: summarize works; empty is a plain ask.
    doc = client.post("/api/documents/summarize", headers=headers,
                      json={"text": "Sangam is an all in one "
                                    "workspace. It helps one "
                                    "person do documents, chat "
                                    "and automation in one place."})
    assert doc.status_code == 200, doc.text
    empty = client.post("/api/documents/summarize",
                        headers=headers, json={"text": "  "})
    assert empty.status_code == 422
    assert "Choose a file or paste the document text" in empty.text  # P51B114-F plain

    # Analyze: month-first dash dates make a dataset.
    dataset = client.post(
        "/api/data-analysis/datasets", headers=headers,
        json={"name": "sales",
              "csv_text": "dt,amt\nAug-15-2026,500\n"
                          "Aug-16-2026,600\n"})
    assert dataset.status_code == 201, dataset.text

    # Automation: natural trigger saves disabled (never
    # auto-activated by this journey), plain name refusal.
    bad = client.post("/api/automations", headers=headers, json={
        "name": "", "trigger": "daily 07:00", "action": "chat",
        "config": {"message": "drink water"}, "enabled": False})
    assert bad.status_code == 422
    assert "Enter an automation name" in bad.text
    auto = client.post("/api/automations", headers=headers, json={
        "name": "Morning note", "trigger": "daily 07:00",
        "action": "chat",
        "config": {"message": "drink water"}, "enabled": False})
    assert auto.status_code == 201, auto.text
    listed = client.get("/api/automations", headers=headers)
    assert listed.status_code == 200
    rows = listed.json()["automations"]
    assert len(rows) == 1 and rows[0]["enabled"] is False

    # Media plain states: blank prompt first, then the
    # honest no-engine state (no env-var/PATH jargon).
    blank = client.post("/api/image/generate", headers=headers,
                        json={"prompt": "  "})
    assert blank.status_code == 422
    assert "Describe the image first" in blank.text
    image = client.post("/api/image/generate", headers=headers,
                        json={"prompt": "a diya lamp"})
    if image.status_code == 503:  # no engine in this VM
        assert "not set up" in image.text
        for jargon in ("PATH", "API_KEY", "pip install"):
            assert jargon not in image.text
