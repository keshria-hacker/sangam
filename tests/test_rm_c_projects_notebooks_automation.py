"""RM-C: projects/notebooks/automation customer journeys.

Reproduced in real Chromium (desktop + 390px): adding a notebook
source meant typing an internal note/file/chat id (a note title
was refused), the source list showed that raw id, and the screens
spoke jargon — Retrieve/context mode/Seed built-ins, raw project
task statuses (in_progress), canvas Node/Edge/subgraph. Sources
are now picked by name, labelled by name, and worded plainly;
stored values never change.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_FRONT = _ROOT / "mainfiles" / "frontend" / "js" / "features"


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (Base, _register_models, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/rmc.db")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    creds = {"username": "rmcuser", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    client.cookies.clear()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    return client, headers


def test_notebook_sources_carry_human_labels(tmp_path, monkeypatch):
    client, headers = _client(tmp_path, monkeypatch)
    nb = client.post("/api/notebooks", headers=headers,
                     json={"name": "Mango Notebook"}).json()
    note = client.post(f"/api/notebooks/{nb['id']}/notes", headers=headers,
                       json={"title": "Mango facts",
                             "content": "Alphonso is sweet."}).json()
    chat_resp = client.post("/api/chats", headers=headers,
                            json={"title": "Mango chat",
                                  "model": "mock::smoke-test"})
    assert chat_resp.status_code in (200, 201), chat_resp.text
    chat = chat_resp.json()
    for kind, ref in (("note", note["id"]), ("chat", chat["id"]),
                      ("url", "https://example.com/mangoes")):
        resp = client.post(f"/api/notebooks/{nb['id']}/sources",
                           headers=headers,
                           json={"kind": kind, "ref": ref,
                                 "context_mode": "excluded"})
        assert resp.status_code == 201, resp.text
    sources = client.get(f"/api/notebooks/{nb['id']}/sources",
                         headers=headers).json()["sources"]
    by_kind = {s["kind"]: s for s in sources}
    assert by_kind["note"]["label"] == "Mango facts"
    assert by_kind["chat"]["label"] == "Mango chat"
    assert by_kind["url"]["label"] == "https://example.com/mangoes"
    # A deleted target labels plainly, never as a raw id.
    assert client.delete(
        f"/api/notebooks/{nb['id']}/notes/{note['id']}",
        headers=headers).status_code == 200
    sources = client.get(f"/api/notebooks/{nb['id']}/sources",
                         headers=headers).json()["sources"]
    note_source = next(s for s in sources if s["kind"] == "note")
    assert note_source["label"] == "That note is no longer there"


def test_notebook_source_picker_and_plain_words():
    js = (_FRONT / "knowledge" / "notebooks.js").read_text(encoding="utf-8")
    assert 'id="nbSourcePick"' in js
    assert "syncNotebookSourcePicker" in js
    assert "Choose a ${words}" in js
    # No customer is asked for an internal id any more.
    assert "file id, note id, or chat id" not in js
    assert "Enter a source reference first" not in js
    for jargon in ("Context mode controls what retrieval sees",
                   "<h5>Retrieve</h5>", "Seed built-ins",
                   "Structural context (parents"):
        assert jargon not in js, jargon
    assert "Find in this notebook" in js
    assert "s.label || s.ref" in js


def test_project_task_status_plain_labels():
    js = (_FRONT / "knowledge" / "projects.js").read_text(encoding="utf-8")
    assert "in_progress: 'In progress'" in js
    assert "in_review: 'Being checked'" in js
    assert "badge.textContent = TASK_STATUS_LABELS[task.status]" in js
    assert "new Option(TASK_STATUS_LABELS[s] || s, s)" in js


def test_workflow_canvas_plain_words():
    js = (_FRONT / "workflows" / "workflows.js").read_text(encoding="utf-8")
    for jargon in ("Add edge</button>", "<h4>Node: ",
                   "Group selected into subgraph",
                   'placeholder="Subgraph name"'):
        assert jargon not in js, jargon
    assert "Add wire</button>" in js
    assert "<h4>Step: " in js
