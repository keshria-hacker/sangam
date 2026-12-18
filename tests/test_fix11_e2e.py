"""FIX11-E2E pins: customer E2E round 11.

Evidence: tests/e2e/probe_fix11_e2e.py (real server + Chromium +
real qwen2.5:0.5b, journeys F01-F31) and
docs/planning/fix11/FIX11-E2E.md.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/e2e11.db")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    r = client.post("/api/auth/register",
                    json={"username": "demo11",
                          "password": "Demo-Password-123"})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


def _transcript(title="Imported chat", content="hi"):
    return json.dumps({
        "format": "sangam.chat", "version": 1,
        "conversation": {"title": title, "model": "ollama::qwen2.5:0.5b"},
        "messages": [{"role": "user", "content": content},
                     {"role": "assistant", "content": "hello"}],
    }).encode()


def test_sangam_transcript_reimport_dedupes(tmp_path, monkeypatch):
    """F06 defect: foreign imports deduped by fingerprint, but a
    Sangam export re-imported twice duplicated the conversation in
    history. Same file -> same chat, deduplicated; preview says so;
    an edited transcript is a different chat and imports new."""
    client = _client(tmp_path, monkeypatch)
    h = {**_auth(client), "Content-Type": "application/json"}
    body = _transcript()
    first = client.post("/api/chats/import", headers=h, content=body)
    assert first.status_code == 201, first.text
    again = client.post("/api/chats/import", headers=h, content=body)
    assert again.status_code in (200, 201), again.text
    assert again.json()["id"] == first.json()["id"]
    assert again.json().get("deduplicated") is True
    chats = client.get("/api/chats", headers=h).json()
    rows = chats if isinstance(chats, list) else chats.get("chats", [])
    assert [c["title"] for c in rows].count("Imported chat") == 1
    preview = client.post("/api/chats/import/preview", headers=h,
                          content=body)
    assert preview.status_code == 200, preview.text
    assert preview.json()["duplicate_count"] == 1
    edited = client.post("/api/chats/import", headers=h,
                         content=_transcript(content="hi, edited"))
    assert edited.status_code == 201, edited.text
    assert edited.json()["id"] != first.json()["id"]


def test_second_login_supersedes_first_plainly(tmp_path, monkeypatch):
    """F04: deliberate single-session design — a second browser login
    supersedes the first with a plain 401 (never a crash), settings
    persist, and the surviving session works. The phone's paired
    device token is separate (F15)."""
    client = _client(tmp_path, monkeypatch)
    h1 = _auth(client)
    r = client.post("/api/auth/login",
                    json={"username": "demo11",
                          "password": "Demo-Password-123"})
    assert r.status_code == 200, r.text
    body = r.json()
    h2 = {"Authorization": f"Bearer {body['access_token']}",
          "X-CSRF-Token": body["csrf_token"]}
    client.cookies.clear()  # else the 2nd login's cookie masks bearer
    assert client.get("/api/artifacts", headers=h1).status_code == 401
    assert client.get("/api/artifacts", headers=h2).status_code == 200


def test_mermaid_semicolon_statements_import_fully():
    """F10 defect: valid Mermaid ``graph TD; A-->B`` imported as an
    EMPTY diagram with valid=True and no warning (the header swallowed
    the rest of its line); ``A-->B; B-->C`` lost B. Semicolons are
    statement separators except inside quoted/bracketed labels."""
    from backend.diagram_import import export_standalone_svg, import_diagram_ir

    r = import_diagram_ir("mermaid", "graph TD; Alpha-->Beta")
    assert [n["label"] for n in r["nodes"]] == ["Alpha", "Beta"]
    assert len(r["diagram"]["connections"]) == 1
    assert "Alpha" in export_standalone_svg(r["diagram"])
    r = import_diagram_ir("mermaid", "graph TD\nA-->B; B-->C")
    assert [n["label"] for n in r["nodes"]] == ["A", "B", "C"]
    assert len(r["diagram"]["connections"]) == 2
    r = import_diagram_ir("mermaid", 'flowchart TD\nA["a;b"]-->B')
    assert [n["label"] for n in r["nodes"]] == ["a;b", "B"]
