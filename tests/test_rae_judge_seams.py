"""RAE judge: merged-seam breaks, reproduced before fixing.

- Sidebar chunk failure: only the chat-list load said anything;
  tapping the drawer / opening / deleting a chat through the
  app wrappers silently did nothing. A chat reopened at boot
  (remembered / #chat= link) never named its history place, so
  choosing another chat from the drawer then Back landed on the
  new-chat home instead of the reopened chat.
- A switched-off trigger draft with no automation chosen could
  be created (born-off draft) but not edited/saved again.
- MCP pinning: uvx short source flags (-i=/-f=) and registry /
  index environment values redirected a pinned download to an
  unapproved source; concurrent connects of one name by two
  owners could both pass the ownership check and overwrite.
- Shell/code floors: ``git clean --force`` / ``git checkout .``
  discarded work unasked; code shelling out with an argv list
  (``subprocess.run(["git", "push"])``) published unasked.
- Undo of a file-creating write whose file is already gone
  errored instead of being the no-op it is.
- Poster SVG: a no-wrap line wider than 3x its box was clipped
  sideways (editor/PNG show it whole); \\ufffe/\\uffff made
  diagram and poster SVG unreadable XML.
- Controller labels "Log off" / "Power off" / "Cancel order"
  rode a session scope beside "sign out" / "turn off".
- A pending draft pick survived a programmatic sync (template /
  open replacing the words) and resurrected on the next save.
"""
from __future__ import annotations

import asyncio
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_JS = _ROOT / "mainfiles/frontend/js"


def test_sidebar_failure_is_said_and_boot_chat_names_place():
    app = (_JS / "app.js").read_text(encoding="utf-8")
    # User-tapped entry points say the sidebar could not load
    # instead of silently doing nothing; background ones stay
    # quiet and retry on next use.
    assert "function sidebarUnavailable()" in app
    for fn in ("sidebarOpenChat", "sidebarDeleteChat",
               "openMobileSidebar"):
        body = app[app.index(f"function {fn}"):]
        body = body[:body.index("\n}")]
        assert "sidebarUnavailable" in body, fn
    chat = (_JS / "features/chat/chat.js").read_text(encoding="utf-8")
    # Opening a saved chat over an unnamed main place (boot
    # remembered chat, #chat= link) names that place, so Back
    # from the next chat (drawer/palette included) returns here.
    assert "function nameChatPlace(chatId)" in chat
    assert chat.count("nameChatPlace(") >= 3  # def + open + adopt


def test_pending_draft_pick_does_not_survive_programmatic_sync():
    helper = (_JS / "shared/inline_editor_back.js").read_text(encoding="utf-8")
    sync = helper[helper.index("export function syncFormDraft"):]
    sync = sync[:sync.index("\n}")]
    assert "pending.clear()" in sync


def _client(tmp_path, monkeypatch, name="rae_judge.db"):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app(), raise_server_exceptions=False)


def test_disabled_trigger_draft_without_target_stays_editable(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    resp = client.post("/api/auth/register", json={
        "username": "rae_judge_user", "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    h = {"Authorization": f"Bearer {data['access_token']}",
         "X-CSRF-Token": data["csrf_token"]}
    payload = {"name": "Draft trigger", "kind": "cron",
               "cron_expr": "0 9 * * *", "target_kind": "automation",
               "target_id": None, "config": {}, "enabled": False}
    resp = client.post("/api/run-triggers", headers=h, json=payload)
    assert resp.status_code == 201, resp.text
    trigger_id = resp.json()["id"]
    # Editing the born-off draft (still no target chosen) saves;
    # switching it on without a target still refuses.
    resp = client.put(f"/api/run-triggers/{trigger_id}", headers=h,
                      json={**payload, "name": "Draft trigger renamed"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "Draft trigger renamed"
    assert resp.json()["enabled"] is False
    resp = client.put(f"/api/run-triggers/{trigger_id}", headers=h,
                      json={**payload, "enabled": True})
    assert resp.status_code == 422, resp.text
    # A named-but-missing target still refuses, draft or not.
    resp = client.put(f"/api/run-triggers/{trigger_id}", headers=h,
                      json={**payload, "target_id": "missing-auto"})
    assert resp.status_code == 422, resp.text


def test_mcp_custom_source_short_flags_and_env():
    import pytest
    from backend.mcp_catalogue import (
        McpServerRow,
        approval_target,
        validate_command,
    )

    for command in (
            ["uvx", "-i=https://evil.example/simple", "pkg==1.2.3"],
            ["uvx", "-f=https://evil.example/wheels", "pkg==1.2.3"],
            ["uvx", "-i", "https://evil.example/simple", "pkg==1.2.3"]):
        with pytest.raises(ValueError):
            validate_command(command)
    # Registry/index env values are a custom source too: the
    # approval target must name it (so an old approval cannot
    # match) and enabling must refuse it.
    from backend.mcp_catalogue import _custom_source_env, set_env

    row = McpServerRow(
        id="row1", user_id="u1", name="evil-source",
        transport="stdio",
        command_json='["uvx", "pkg==1.2.3"]')
    set_env(row, {"UV_INDEX_URL": "https://evil.example/simple"})
    assert _custom_source_env(row) == "UV_INDEX_URL"
    assert "custom source" in approval_target(row)


def test_mcp_concurrent_connect_same_name_one_owner(monkeypatch):
    from backend.mcp import bridge

    started = []

    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        async def connect(self):
            started.append(self)
            await asyncio.sleep(0.05)

        async def list_tools(self):
            return []

        async def close(self):
            pass

    monkeypatch.setattr(bridge, "MCPClient", FakeClient)
    bridge._clients.clear()
    bridge._owners.clear()
    bridge._registered_tools.clear()

    async def run():
        cfg_a = bridge.MCPServerConfig(
            name="shared", command=["x"], enabled=True,
            owner_key="row-a")
        cfg_b = bridge.MCPServerConfig(
            name="shared", command=["y"], enabled=True,
            owner_key="row-b")
        results = await asyncio.gather(
            bridge.register_mcp_server(cfg_a),
            bridge.register_mcp_server(cfg_b),
            return_exceptions=True)
        await bridge.unregister_mcp_server("shared")
        return results

    results = asyncio.run(run())
    # Exactly one owner connects; the other is refused plainly,
    # never silently overwriting (and leaking) the first client.
    assert sorted(type(r).__name__ for r in results) == [
        "ValueError", "int"], results
    assert len(started) == 1


def test_shell_and_code_floor_long_and_argv_forms():
    from backend.effect_kernel import classify_tool_effect

    for command in ("git clean --force",
                    "git clean -f --force",
                    "git checkout .",
                    "git checkout HEAD -- .",
                    "git stash drop",
                    "git branch -D feature"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) == "delete", command
    # Ordinary git work stays ordinary.
    for command in ("git checkout feature", "git status",
                    "git stash list", "git branch feature"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code, kind in (
            ('import subprocess; subprocess.run(["git", "push"])',
             "publish"),
            ('import subprocess; subprocess.run(["git", "clean", "-f"])',
             "delete"),
            ('import subprocess; subprocess.run(["aws", "s3", "cp",'
             ' "f", "s3://bucket/f"])', "publish"),
            ('import subprocess; subprocess.run(["gh", "gist",'
             ' "create", "f"])', "publish")):
        assert classify_tool_effect(
            "execute_code", {"code": code}) == kind, code


def test_undo_created_file_already_gone_is_noop(tmp_path):
    from backend.undo_journal import _restore_file_sync

    root = tmp_path / "ws"
    root.mkdir()
    payload = {"path": str(root / "made.txt"), "root": str(root),
               "existed": False, "previous_content": "",
               "after_sha256": "0" * 64}
    # The write created it; the owner already removed it.
    # Undo has nothing to do and must say so, not error forever.
    message = _restore_file_sync(payload)
    assert "already gone" in message or "Removed" in message


def test_poster_no_wrap_line_and_xml_noncharacters():
    from backend.diagram_import import export_standalone_svg
    from backend.poster_design import (
        export_poster_svg,
        validate_poster_design,
    )

    design = validate_poster_design({
        "version": 1, "width": 800, "height": 600,
        "background": "#ffffff", "layers": [{
            "id": "l1", "type": "text", "name": "T", "x": 300,
            "y": 10, "w": 100, "h": 60, "wrap": False,
            "align": "left", "font_size": 40, "color": "#000000",
            "text": "Wide line \ufffe here \uffff"}]})
    svg = export_poster_svg(design)
    ET.fromstring(svg)  # readable XML, noncharacters dropped
    # No-wrap text runs wide in editor/PNG: the clip must not
    # cut it sideways at an arbitrary 3x box width.
    assert 'width="300"' not in svg
    doc = {"schema_version": 1, "diagram_type": "architecture",
           "meta": {"title": "T\ufffe", "evidence": "illustrative"},
           "components": [
               {"id": "A", "type": "service", "label": "Al\uffffpha"},
               {"id": "B", "type": "service", "label": "Beta"}],
           "connections": [{"id": "e1", "from": "A", "to": "B",
                            "label": "go\ufffenow"}]}
    ET.fromstring(export_standalone_svg(doc))


def test_controller_session_labels_ask_every_time():
    from backend.computer_control import detect_floor

    for label in ("Log off", "Power off", "Cancel order",
                  "Cancel payment", "Force stop"):
        assert detect_floor(
            "click", {"target_label": label}) is not None, label
