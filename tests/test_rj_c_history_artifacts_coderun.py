"""Round J lane C: chat history/search + artifacts + code runner.

Measured in real Chromium (desktop 1280 + phone 390, live backend,
seeded chats/artifacts) plus API probes:

- Chat search "CAFÉ" matched the chat (variant-OR predicate) but
  match_snippet was None: the snippet query used a single
  icontains form, and SQLite LIKE folds ASCII case only, so the
  result showed no explanation of why it matched.
- Artifact list search "CAFÉ" found nothing titled "Café notes"
  (title and content legs both single-form icontains), while chat
  search found the same word.

Journeys verified working (no defect): sidebar search + snippet +
no-results words desktop/mobile, open chat, Run Python block
(output, error words, timeout, 8k truncation, non-Python refusal),
Edit code -> save -> version kept -> Run edited code, Open code in
Documents artifact panel desktop/mobile, chat delete -> Undo.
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


def _api_client(tmp_path, monkeypatch, db_name="rjc.db"):
    from backend.config import settings
    from backend.database import (Base, _register_models, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="rjc_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_chat_search_non_ascii_case_keeps_match_snippet(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/chats/import", headers=headers, json={
        "format": "sangam.chat", "version": 1,
        "conversation": {"title": "Budget planning"},
        "messages": [
            {"role": "user", "content": "How do I plan a budget?"},
            {"role": "assistant",
             "content": "Use the 50/30/20 rule, café costs included."}]})
    assert resp.status_code == 201, resp.text
    for query in ("café", "CAFÉ", "Café"):
        rows = client.get("/api/chats", headers=headers,
                          params={"q": query}).json()
        assert [r["title"] for r in rows] == ["Budget planning"], query
        assert rows[0]["match_snippet"] and \
            "café costs" in rows[0]["match_snippet"], (query, rows)


def test_artifact_search_non_ascii_case_matches_title_and_content(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/artifacts", headers=headers, json={
        "title": "Café notes", "type": "markdown",
        "content": "the café body"})
    assert resp.status_code == 201, resp.text
    for query in ("café", "CAFÉ", "Café"):
        for params in ({"q": query},
                       {"q": query, "search_content": "true"}):
            body = client.get("/api/artifacts", headers=headers,
                              params=params).json()
            assert [a["title"] for a in body["artifacts"]] == \
                ["Café notes"], params
    # ASCII search unchanged, and a true no-match stays empty.
    body = client.get("/api/artifacts", headers=headers,
                      params={"q": "notes"}).json()
    assert [a["title"] for a in body["artifacts"]] == ["Café notes"]
    body = client.get("/api/artifacts", headers=headers,
                      params={"q": "nomatchxyz"}).json()
    assert body["artifacts"] == []


def test_case_variants_ascii_single_form():
    from backend.api_routes.common import case_variants

    assert case_variants("budget") == ["budget"]
    assert "café" in case_variants("CAFÉ")
    assert "CAFÉ" in case_variants("café")
