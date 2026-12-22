"""P51 batch7 agent C: customer E2E features, new defects.

Probed documents/analyze/research/automation/media/design/code-run/
settings/QR plain states with no model. Held: LAN-off pairing 403
plain, automation invalid trigger/action plain 422s, research Hindi
plan/run, image no-engine 503, provider-key plain 503, diagram lint
not-a-diagram. Defects fixed:

- Impossible calendar dates extracted as real dates (all forms).
- Hindi words fragmented in document scoring; irrelevant sentence
  cited; Hindi no-match answer was English-only.
- Hindi download fallback filename was literally "pdf".
- Image status leaked raw "No module named 'gradio_client'".
- Pairing/media/settings errors terse with no next step.
- Diagram lint note was internal jargon.
- Hindi instant twins (धन्यवाद/नमस्ते/आज का दिन/2 जमा 3) fell through.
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
    from backend.database import (Base, _register_models, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b7c.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="p51b7c_user"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_impossible_dates_are_not_dates():
    from backend.document_capability import (extract_entities,
                                             extract_structured)

    for bad in ("31/02/2026", "2026-13-45", "2026-02-29", "13/13/2026",
                "00/01/2026", "31 फरवरी 2026", "29 फरवरी 2023",
                "February 31, 2026", "31 February 2026"):
        assert extract_entities(bad)["dates"] == [], bad
    for good in ("29/02/2024", "15 अगस्त 2026", "१५/०८/२०२६",
                 "August 15, 2026", "2024-02-29"):
        assert extract_entities(good)["dates"] == [good], good
    out = extract_structured(
        "जन्म तिथि: 31/02/2000, सही तिथि 15/08/2000",
        {"fields": [{"name": "dob", "label": "जन्म तिथि",
                     "type": "date"}]})
    assert out["fields"]["dob"] == "15/08/2000"


def test_hindi_synthesis_matches_content_only():
    from backend.document_capability import (_words,
                                             synthesize_across_files)

    assert _words("बिल्ली क्या करती है?") == ["बिल्ली", "क्या",
                                             "करती", "है"]
    out = synthesize_across_files(
        [{"name": "a",
          "text": "बिल्ली दिन भर सोती है। कुत्ता भौंकता है।"}],
        "बिल्ली क्या करती है?")
    assert out["answer"] == "बिल्ली दिन भर सोती है।"
    assert len(out["citations"]) == 1
    miss = synthesize_across_files(
        [{"name": "a", "text": "Cats sleep all day."}],
        "बिल्ली क्या करती है?")
    assert "नहीं मिली" in miss["answer"]


def test_hindi_download_fallback_has_a_name():
    from backend.api_routes.common import content_disposition

    header = content_disposition("टेस्ट.pdf")
    assert 'filename="download.pdf"' in header
    assert "filename*=UTF-8''" in header  # real Hindi name kept
    assert 'filename="report.pdf"' in content_disposition("report.pdf")
    assert 'filename="download"' in content_disposition("टेस्ट")


def test_hindi_instant_twins():
    from backend.instant_commands import parse_instant_command as pic

    assert pic("धन्यवाद") == {"command": "greeting", "kind": "thanks"}
    assert pic("शुक्रिया") == {"command": "greeting", "kind": "thanks"}
    assert pic("नमस्ते") == {"command": "greeting", "kind": "hello"}
    assert pic("आज का दिन कौन सा है") == {"command": "date"}
    assert pic("2 जमा 3")["expression"] == "2+3"
    assert pic("10 घटा 4")["expression"] == "10-4"
    assert pic("दो जमा तीन")["expression"] == "2+3"


def test_plain_states_via_api(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)

    r = client.get("/api/devices/pairing/nope123", headers=headers)
    assert r.status_code == 404
    assert "fresh pairing code" in r.json()["detail"]

    r = client.get("/api/media/nope", headers=headers)
    assert r.status_code == 400
    assert "media history" in r.json()["detail"]

    r = client.put("/api/user/settings", headers=headers,
                   json={"settings": {"theme": "banana"}})
    assert r.status_code == 422
    assert "nothing was saved" in r.json()["detail"]

    r = client.get("/api/image/status", headers=headers)
    assert r.status_code == 200
    assert "No module named" not in r.text
    assert "gradio_client" not in r.text

    r = client.post("/api/diagrams/lint", headers=headers,
                    json={"mermaid": "flowchart TD\n A-->B"})
    assert r.status_code == 200
    assert "4px" not in r.json()["note"]
    assert "overlaps" in r.json()["note"]

    # Hindi document download: fallback name is a real filename.
    r = client.post("/api/skills/documents/generate", headers=headers,
                    json={"format": "md", "title": "टेस्ट",
                          "sections": [{"heading": "परिचय",
                                        "body": "नमस्ते"}]})
    assert r.status_code == 200, r.text
    assert 'filename="download.md"' in r.headers["content-disposition"]
