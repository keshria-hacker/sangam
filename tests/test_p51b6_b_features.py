"""P51 batch6 agent B: features perfect backend, new defects.

Probed analyze/data, code Run, documents, email/automation/
approval/undo/media honest states, research, Hindi/Hinglish
instant forms and scrub parity. Held (pinned by neighbours):
email draft-only (no send tool), approval matrix parity,
no-engine image/TTS/STT 503s, undo-empty 409. Defects fixed:

- Chart title named columns[0] ("a by a") not the plotted label.
- Hindi schema labels were dropped; "पाँच लाख रुपये"/"दस प्रतिशत"
  extracted as nothing.
- SystemExit came back raw; "Python 3"/"python3.11" Run refused.
- Hinglish sums/note/reminder/date forms fell through or saved
  the verb as note text.
- Night-mining redaction was weaker than the canonical scrubber
  (Aadhaar/PAN/UPI/card/OTP rode through); lowercase PAN too.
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
    from backend.database import Base, _register_models, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b6b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    return TestClient(create_app())


def _auth(client, username="p51b6b_user"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_chart_title_names_plotted_label():
    from backend.data_analysis import parse_csv, recommend_chart

    bar = recommend_chart(parse_csv("a,b\n5,x\n6,y\n"))
    assert bar["chart"]["title"] == "a by b"
    line = recommend_chart(parse_csv(
        "sales,day\n10,2026-08-15\n20,2026-08-16\n"))
    assert line["chart"]["title"] == "sales by day"


def test_hindi_label_and_word_amounts():
    from backend.document_capability import extract_entities, extract_structured

    found = extract_entities("कीमत पाँच लाख रुपये है, छूट दस प्रतिशत")
    assert "पाँच लाख रुपये" in found["money"]
    assert "दस प्रतिशत" in found["percentages"]
    out = extract_structured(
        "नाम: अभिषेक\nउम्र: 21",
        {"fields": [{"name": "name", "label": "नाम"},
                    {"name": "age", "label": "उम्र",
                     "type": "number"}]})
    assert out["fields"] == {"name": "अभिषेक", "age": 21}
    assert out["found"] == 2


def test_code_run_systemexit_and_language_labels(tmp_path, monkeypatch):
    from backend.programmatic_tools import plain_runtime_error

    plain = plain_runtime_error("SystemExit: 0")
    assert "ended itself on purpose" in plain
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    for language in ("Python 3", "python3.11", "py3.12"):
        r = client.post("/api/chat/code-run", headers=headers, json={
            "code": "print(2+2)", "language": language})
        assert r.status_code == 200, (language, r.text)
        assert r.json()["output"].strip() == "4"
    r = client.post("/api/chat/code-run", headers=headers, json={
        "code": "console.log(1)", "language": "javascript"})
    assert r.status_code == 422
    assert "Python only" in r.json()["detail"]


def test_hinglish_instant_forms():
    from backend.instant_commands import parse_instant_command as pic

    assert pic("2+2 kitna hota hai")["expression"] == "2+2"
    assert pic("2+2 calculate karo")["expression"] == "2+2"
    assert pic("5 guna 4")["expression"] == "5*4"
    assert pic("100 ko 4 se bhaag do")["expression"] == "100/4"
    assert pic("100 ko 0 se bhaag do") is None
    assert pic("jod karo 2 aur 3")["expression"] == "2+3"
    assert pic("note likho: doodh lena hai")["text"] == "doodh lena hai"
    assert pic("note karo doodh lena hai")["text"] == "doodh lena hai"
    assert pic("नोट लिखो दूध लेना है")["text"] == "दूध लेना है"
    assert pic("kal kaun sa din hoga") == {
        "command": "date", "offset_days": 1}
    assert pic("parso kya date hai") == {
        "command": "relative_date", "days": 2}
    assert pic("aaj se 10 din baad kya date hogi") == {
        "command": "relative_date", "days": 10}
    assert pic("10 din pehle kya date thi") == {
        "command": "relative_date", "days": -10}
    rem = pic("kal subah 7 baje yaad dilana dawai leni hai")
    assert rem["title"] == "dawai leni hai"
    assert rem["due"] == {"kind": "day_at", "day": "tomorrow",
                          "hour": 7, "minute": 0}
    rem = pic("kal shaam 5 baje reminder lagao call karna hai")
    assert rem["due"]["hour"] == 17
    rem = pic("parso raat 9:30 baje yaad dilao bill bharna hai")
    assert rem["due"] == {"kind": "in_days_at", "days": 2,
                          "hour": 21, "minute": 30}
    # No title / ordinary chat still falls through.
    assert pic("kal subah 7 baje reminder lagao") is None
    assert pic("note likho essay on my school") is not None  # note verb


def test_scrub_parity_night_and_lowercase_pan():
    from backend.night_mining import redact
    from backend.response_events import redact_pii

    for sample in ("aadhaar 2345 6789 0123", "pan abcde1234f",
                   "upi ram@okhdfcbank", "otp is 482913",
                   "card 4111 1111 1111 1111",
                   "gstin 22ABCDE1234F1Z5"):
        out = redact(sample)
        assert "2345" not in out and "abcde1234f" not in out
        assert "ram@okhdfcbank" not in out and "482913" not in out
        assert "4111" not in out and "22ABCDE" not in out
    assert "abcde1234f" not in redact_pii("pan abcde1234f")
    assert redact("todo buy milk") == "todo buy milk"


def test_email_draft_never_sends_and_undo_empty(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client, "p51b6b_mail")
    r = client.post("/api/email/drafts", headers=headers, json={
        "to": "x@example.com", "subject": "Hi", "body": "hello"})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "draft"
    assert r.json()["sent_at"] is None
    # No account configured: explicit send refuses, draft stays.
    draft_id = r.json()["id"]
    r = client.post(f"/api/email/drafts/{draft_id}/send",
                    headers=headers, json={})
    assert r.status_code in (400, 409, 422, 503), r.text
    r = client.get("/api/email/drafts", headers=headers)
    assert r.json()["drafts"][0]["status"] == "draft"
    r = client.post("/api/undo/last", headers=headers, json={})
    assert r.status_code == 409
    assert "nothing to undo" in r.json()["detail"]
