"""Lane G2: search + library/knowledge regressions.

Measured in real Chromium (desktop 1280 + phone 390, live backend,
seeded chats/file/memory):

- Chat/file/knowledge/global search matched body text but showed a
  bare title/filename — no snippet saying why the result was there.
- Sidebar search showed two clear × (native + custom).
- Knowledge search: "1 results", "memorys", ArrowDown did nothing,
  Escape left the query stranded.
- Library skills search: "0 matching skills" above unfiltered
  sections that stayed on the page.
- Deleting an uploaded file was permanent with no Undo, while
  chat/memory deletes restore; the old "… uploaded." status stayed
  beside "… deleted." and Knowledge header counts went stale.
"""
from __future__ import annotations

import asyncio
import gzip
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def _api_client(tmp_path, monkeypatch, db_name="g2.db"):
    from backend.config import settings
    from backend.database import (Base, _register_models, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="g2_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_chat(client, headers, title, message):
    resp = client.post("/api/chats/import", headers=headers, json={
        "format": "sangam.chat", "version": 1,
        "conversation": {"title": title},
        "messages": [{"role": "user", "content": message},
                     {"role": "assistant", "content": "Noted."}]})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _seed_file(client, headers, name="trip-notes.md",
               body=b"# Trip notes\nThe lighthouse keeper collects "
                    b"ambergris samples every monsoon.\n"):
    resp = client.post("/api/files", headers=headers,
                       files={"file": (name, body, "text/markdown")})
    assert resp.status_code == 200, resp.text
    return resp.json()["file_id"]


# --- snippet helper ---------------------------------------------------

def test_match_snippet_windows_and_terms():
    from backend.api_routes.common import match_snippet, search_terms

    text = "word " * 40 + "the quokka sanctuary opens" + " tail" * 40
    snippet = match_snippet(text, ["sanctuary"])
    assert snippet and "quokka sanctuary opens" in snippet
    assert snippet.startswith("…") and snippet.endswith("…")
    assert len(snippet) <= 142
    assert match_snippet("nothing here", ["sanctuary"]) is None
    assert match_snippet(None, ["x"]) is None
    assert match_snippet("a\n\n b\tquokka", ["QUOKKA"]) == "a b quokka"
    assert search_terms('"exact phrase"') == ["exact phrase"]
    assert search_terms("cat  budget") == ["cat", "budget"]
    assert search_terms("  ") == []


# --- backend search snippets ------------------------------------------

def test_chat_search_returns_match_snippet(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "g2chat.db")
    headers = _auth(client)
    _seed_chat(client, headers, "Weekend plans",
               "The quokka sanctuary opens at dawn near the river.")
    _seed_chat(client, headers, "Sanctuary guide", "Opening hours.")
    rows = client.get("/api/chats?q=sanctuary", headers=headers).json()
    by_title = {row["title"]: row for row in rows}
    assert "quokka sanctuary opens" in \
        by_title["Weekend plans"]["match_snippet"]
    # Title-only match: no body snippet needed or invented.
    assert by_title["Sanctuary guide"]["match_snippet"] is None
    # Plain list carries no snippet.
    rows = client.get("/api/chats", headers=headers).json()
    assert all(row["match_snippet"] is None for row in rows)


def test_file_and_knowledge_search_return_snippets(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "g2file.db")
    headers = _auth(client)
    _seed_file(client, headers)
    _seed_chat(client, headers, "Weekend plans",
               "The quokka sanctuary opens at dawn.")
    files = client.get("/api/files?q=ambergris",
                       headers=headers).json()["files"]
    assert len(files) == 1
    assert "ambergris samples" in files[0]["match_snippet"]
    # Filename-only match stays snippetless.
    files = client.get("/api/files?q=trip-notes",
                       headers=headers).json()["files"]
    assert files[0]["match_snippet"] is None

    results = client.get("/api/knowledge/search?q=ambergris",
                         headers=headers).json()["results"]
    doc = [r for r in results if r["type"] == "document"][0]
    assert "ambergris samples" in doc["snippet"]
    results = client.get("/api/knowledge/search?q=sanctuary",
                         headers=headers).json()["results"]
    chat = [r for r in results if r["type"] == "chat"][0]
    assert "quokka sanctuary" in chat["snippet"]


# --- file delete undo ---------------------------------------------------

def test_file_delete_is_undoable(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "g2undo.db")
    headers = _auth(client)
    file_id = _seed_file(client, headers)
    resp = client.delete(f"/api/files/{file_id}", headers=headers)
    assert resp.status_code == 204, resp.text
    entry_id = resp.headers.get("x-sangam-undo-entry")
    assert entry_id, "delete must offer its undo entry"
    assert client.get("/api/files", headers=headers).json()["files"] == []

    resp = client.post(f"/api/undo/{entry_id}", headers=headers, json={})
    assert resp.status_code == 200, resp.text
    assert "back in Files" in resp.json()["message"]
    files = client.get("/api/files", headers=headers).json()["files"]
    assert [f["id"] for f in files] == [file_id]
    # Original bytes and extracted text restored; search finds it.
    preview = client.get(f"/api/files/{file_id}/preview",
                         headers=headers).json()
    assert "ambergris" in preview["preview"]
    assert preview["original_download_available"] is True
    found = client.get("/api/files?q=ambergris",
                       headers=headers).json()["files"]
    assert [f["id"] for f in found] == [file_id]
    # Exactly once.
    resp = client.post(f"/api/undo/{entry_id}", headers=headers, json={})
    assert resp.status_code != 200


def test_oversized_file_delete_offers_no_undo(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "g2big.db")
    headers = _auth(client)
    big = b"x" * 1_300_000
    file_id = _seed_file(client, headers, name="big.txt", body=big)
    resp = client.delete(f"/api/files/{file_id}", headers=headers)
    assert resp.status_code == 204, resp.text
    assert resp.headers.get("x-sangam-undo-entry") is None


# --- frontend pins ------------------------------------------------------

def test_sidebar_search_one_clear_and_snippet():
    css = _read("css/style.css")
    assert ".sidebar-search input::-webkit-search-cancel-button" \
        "{display:none;}" in css
    sidebar = _read("js/features/sidebar/sidebar.js")
    assert "chat.match_snippet || chat.summary" in sidebar
    assert "c.match_snippet" in sidebar  # render fingerprint


def test_knowledge_search_keyboard_grammar_snippet():
    knowledge = _read("js/features/knowledge/knowledge.js")
    assert "result${results.length === 1 ? '' : 's'}" in knowledge
    assert "memory: 'Memories'" in knowledge
    assert "kn-search-snippet" in knowledge
    assert "event.key === 'ArrowDown' || event.key === 'ArrowUp'" \
        in knowledge
    assert "searchInput.value = '';" in knowledge  # Escape clears
    assert "sangam:files-changed" in knowledge  # header counts refresh


def test_files_workspace_snippet_undo_and_stale_status():
    files = _read("js/features/knowledge/files.js")
    assert "file.match_snippet" in files
    assert "X-Sangam-Undo-Entry" in files
    assert "label: 'Undo'" in files
    assert "too large for undo" in files
    assert "uploadStatus.textContent = '';" in files
    assert "sangam:files-changed" in files


def test_library_search_empty_state_and_sections():
    library = _read("js/features/library/library.js")
    assert "searchNoResults(search.value.trim())" in library
    assert "matching skill${count === 1 ? '' : 's'}" in library
    assert "'#libNewSkill, #libSkillProposals, #libSkillsV2'" in library


def test_palette_snippet_hints():
    palette = _read("js/features/palette/palette.js")
    assert "chat.match_snippet || 'Conversation'" in palette
    assert "hint: snippet ||" in palette


def test_first_load_within_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz  # budget, never raised
