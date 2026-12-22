"""P51 batch5 agent B: features perfect, small/no model, new defects.

Probed analyze, code Run, documents/office, automation, research,
image/audio/design honest states and Hindi/Hinglish forms. Image
and TTS no-engine states already refuse plainly (503 naming the
setup); the defects fixed here:

- Analyze: Hindi month dates ("15 अगस्त 2026") extracted as
  nothing, "rs 500"/"RS500" missed, "Rs.500,"/"$5," kept the
  sentence comma, "10 प्रतिशत"/"10 percent" missed, a
  numbers-only document summarised to "" with success, and
  "Dr. Sharma came. Mr. Verma left." split into fragments.
- Code Run: output past 8,000 characters was silently cut (a
  long print looked complete); AssertionError came back raw.
- Office: a newline in a markdown/HTML table cell broke the
  table; CSV "  =2+2" (leading spaces) slipped the formula guard.
- Automation: "0 9 31 2 *" saved enabled and never fired;
  "Daily@9:00" was refused while "daily@09:00" worked.
- Research: Hindi questions got English angle words and kept
  the "?" mid-query.
- Design: prose linted as a nearly-fine diagram.
- Hindi instant forms: "आज क्या तारीख है" / "time kya hua hai"
  fell through to the model.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base, _register_models, get_engine, reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b5b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    return TestClient(create_app())


def _auth(client, username="p51b5b_user"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_analyze_hindi_dates_money_percent():
    from backend.document_capability import extract_entities

    found = extract_entities(
        "Meeting 15 अगस्त 2026 ko hai, dusri 3 मार्च 2026, "
        "teesri जनवरी 5, 2026")
    assert "15 अगस्त 2026" in found["dates"]
    assert "3 मार्च 2026" in found["dates"]
    assert "जनवरी 5, 2026" in found["dates"]

    money = extract_entities(
        "Rs.500, rs 250 aur RS100, kul $5, phir 2 crore rupees")
    assert "Rs.500" in money["money"]
    assert "rs 250" in money["money"]
    assert "RS100" in money["money"]
    assert "$5" in money["money"]
    assert not any(m.endswith(",") for m in money["money"])

    pct = extract_entities("10 प्रतिशत छूट, 20 percent discount, 5% tax")
    assert "10 प्रतिशत" in pct["percentages"]
    assert "20 percent" in pct["percentages"]
    assert "5%" in pct["percentages"]


def test_analyze_summary_never_empty_or_fragmented():
    from backend.document_capability import summarize

    numbers = summarize("123 456 789. 111 222 333. 999 888 777.")
    assert numbers["summary"], "numbers-only summary must not be empty"
    assert "123 456 789." in numbers["summary"]

    abbrev = summarize(
        "Dr. Sharma came today. Mr. Verma also came. "
        "Dr. Sharma spoke well. The meeting ended.")
    assert "Dr." not in abbrev["sentences"]
    assert any(s.startswith("Dr. Sharma") for s in abbrev["sentences"])
    assert any(s.startswith("Mr. Verma") for s in abbrev["sentences"])


def test_code_run_output_cut_is_said_plainly():
    from backend.programmatic_tools import run_programmatic

    result = asyncio.run(run_programmatic(
        "for i in range(1000):\n    print('x' * 50)",
        [], owner_id=1, timeout=10))
    assert result["ok"], result
    assert "Output cut here" in result["output"]
    assert len(result["output"]) > 8000  # note survives the cap

    short = asyncio.run(run_programmatic(
        "print('नमस्ते')", [], owner_id=1, timeout=10))
    assert short["ok"] and "Output cut" not in short["output"]

    failed = asyncio.run(run_programmatic(
        "assert 1 == 2, 'galat hai'", [], owner_id=1, timeout=10))
    assert not failed["ok"]
    assert "check in the code failed" in failed["error"]
    assert "galat hai" in failed["error"]


def test_office_table_cells_and_csv_guard():
    from backend.skills.docgen import generate_document

    md = generate_document(
        "md", "T", rows=[["a", "b"], ["1", "line one\nline two"]])
    assert b"line one<br>line two" in md
    assert b"\nline two |" not in md

    html = generate_document(
        "html", "T", rows=[["a"], ["line one\nline two"]]).decode()
    assert "line one<br>line two" in html

    csv_text = generate_document(
        "csv", "T",
        rows=[["x", "  =2+2"], ["y", "\t=2+2"], ["z", -5]]).decode(
            "utf-8-sig")
    assert "'  =2+2" in csv_text
    assert "'\t=2+2" in csv_text
    assert ",-5" in csv_text  # a real number stays a number


def test_automation_impossible_cron_and_human_forms():
    from backend.automations import (
        compute_next_run, parse_schedule, validate_automation)

    now = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
    err = validate_automation("0 9 31 2 *", "chat")
    assert err and "never happen" in err
    assert validate_automation("0 9 30 2 *", "chat")
    assert validate_automation("0 9 31 4 *", "chat")
    # 29 February is real; a restricted weekday still fires.
    assert validate_automation("0 9 29 2 *", "chat") is None
    assert validate_automation("0 9 31 2 1", "chat") is None

    for trigger in ("Daily@9:00", "DAILY", "Hourly", "Weekdays@9:30"):
        assert validate_automation(trigger, "chat") is None, trigger
        assert parse_schedule(trigger, now=now) is not None, trigger
    assert compute_next_run("Daily@9:00", now=now) == datetime(
        2026, 12, 21, 9, 0, tzinfo=UTC)
    # The pinned strict shapes stay strict.
    assert validate_automation("daily@9", "chat")
    assert validate_automation("0 9 * * mon", "chat")


def test_research_plan_hindi_angles():
    from backend.research.deep_research import plan_queries

    hindi = plan_queries("भारत में सौर ऊर्जा का भविष्य क्या है?", 4)
    assert hindi[0] == "भारत में सौर ऊर्जा का भविष्य क्या है?"
    assert all("?" not in q for q in hindi[1:])
    assert any("प्रमाण" in q for q in hindi)
    assert not any("evidence" in q for q in hindi)

    english = plan_queries("What is solar energy?", 3)
    assert english[0] == "What is solar energy?"
    assert english[1] == "What is solar energy evidence"


def test_diagram_lint_prose_is_not_a_diagram():
    from backend.diagrams import lint_mermaid

    prose = lint_mermaid("yeh diagram nahi hai, bas text hai")
    assert any(i["rule"] == "not-a-diagram" and i["level"] == "error"
               for i in prose)
    assert lint_mermaid("") and lint_mermaid("")[0]["rule"] == \
        "not-a-diagram"

    good = lint_mermaid("flowchart TD\n A[शुरू] --> B[खत्म]")
    assert not any(i["rule"] == "not-a-diagram" for i in good)
    with_init = lint_mermaid(
        "%%{init: {'theme': 'base'}}%%\nsequenceDiagram\n A->>B: hi")
    assert not any(i["rule"] == "not-a-diagram" for i in with_init)


def test_hindi_instant_date_and_time_forms():
    from backend.instant_commands import parse_instant_command

    assert parse_instant_command("आज क्या तारीख है") == \
        {"command": "date"}
    assert parse_instant_command("time kya hua hai") == \
        {"command": "time"}
    assert parse_instant_command("अभी कितने बजे हैं") == \
        {"command": "time"}


def test_no_engine_states_stay_plain(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    image = client.post("/api/image/generate", headers=headers,
                        json={"prompt": "एक सुंदर पहाड़"})
    assert image.status_code == 503, image.text
    assert "not set up" in image.text
    assert "nothing was made" in image.text

    tts = client.post("/api/voice/tts", headers=headers,
                      json={"text": "नमस्ते दुनिया"})
    assert tts.status_code == 503, tts.text
    assert "not set up" in tts.text

    impossible = client.post(
        "/api/automations", headers=headers, json={
            "name": "feb31", "trigger": "0 9 31 2 *",
            "action": "chat", "config": {"message": "hi"}})
    assert impossible.status_code == 422, impossible.text
    assert "never happen" in impossible.text

    human = client.post(
        "/api/automations", headers=headers, json={
            "name": "रोज़ याद दिलाओ", "trigger": "Daily@9:00",
            "action": "chat", "config": {"message": "पानी पियो"}})
    assert human.status_code == 201, human.text
