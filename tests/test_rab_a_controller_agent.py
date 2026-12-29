"""Round AB lane A: controller/agent/MCP/model/file performance.

Reproduced before the fix (mock/local, no live provider):
- Computer control: screen/windows reads counted toward the
  8-step cap but never asked to keep going (unlimited reads);
  Space (activates the focused button, e.g. Send/Delete) had no
  never-Always floor; a drag's drop target was never verified, so
  dragging a file onto a delete/trash target rode a session scope.
- Agent loop: tool results were appended with no preceding
  assistant ``tool_calls`` message, so the next model call carried
  orphan tool messages strict providers reject, and the model
  never saw its own call.
- MCP in agent/code: a server tool named ``search.web`` (dots and
  slashes are legal MCP names) or a long name registered verbatim
  as the function name, which model APIs reject (only
  [A-Za-z0-9_-], at most 64 chars) — one such tool broke the
  whole tool list.
- Auto model: an attached picture (chat ``parts`` / content list /
  ``require_image_input``) never became a routing need, so
  Auto/Cheap picked a text-only model and the send then failed
  with "cannot receive these images" despite a vision model
  being connected.
- Chosen-folder files: a Windows CRLF file could not be edited
  with the model's LF old_text ("not found"), and undo of a CRLF
  write refused claiming the file had changed (hash mismatch).
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --- computer control floors -------------------------------------------

def test_space_key_asks_every_time():
    from backend.computer_control import detect_floor

    # Space activates the focused button — it can send/delete/buy
    # exactly like Enter, so it is never covered by a session scope.
    assert detect_floor("keys", {"keys": ["space"]})
    assert detect_floor("keys", {"keys": ["shift", "space"]})
    assert detect_floor("keys", {"keys": ["ctrl", "s"]}) is None
    assert detect_floor("keys", {"keys": ["tab"]}) is None


def test_double_click_asks_every_time():
    from backend.computer_control import detect_floor

    # A double-click opens/runs whatever it lands on (a program, a
    # file) — unknown effect, asks every time.
    assert detect_floor("click", {"target_label": "Save",
                                  "clicks": 2})
    assert detect_floor("click", {"target_label": "Save",
                                  "clicks": 1}) is None


# --- agent loop message history -----------------------------------------

def _resp(calls=None, text=""):
    tc = [{"id": f"c{i}", "type": "function",
           "function": {"name": n, "arguments": json.dumps(a)}}
          for i, (n, a) in enumerate(calls or [])]
    return {"choices": [{"message": {"content": text, "tool_calls": tc},
                         "finish_reason": "tool_calls" if tc else "stop"}],
            "usage": None}


def test_agent_history_carries_assistant_tool_calls(tmp_path, monkeypatch):
    from backend.code_agent import resolve_approval, run_agent
    from backend.config import settings

    (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    seen = []
    seq = [_resp([("read_file", {"path": "a.txt"})], text="Reading."),
           _resp(text="done")]

    class Script:
        async def complete_with_tools(self, model, messages, tools):
            seen.append(json.loads(json.dumps(messages)))
            return seq.pop(0)

    async def main():
        steps = []
        async for step in run_agent(
                "task", "mock::x", None, provider_adapter=Script(),
                max_tools_per_turn=0):
            steps.append(step)
            if step.kind == "approval_needed":
                assert resolve_approval(step.approval_id, True)
        return steps

    asyncio.run(main())
    second = seen[1]
    roles = [m["role"] for m in second]
    tool_at = roles.index("tool")
    assistant = second[tool_at - 1]
    assert assistant["role"] == "assistant", second
    calls = assistant.get("tool_calls") or []
    assert len(calls) == 1, assistant
    assert calls[0]["id"] == second[tool_at]["tool_call_id"] == "c0"
    assert calls[0]["function"]["name"] == "read_file"
    assert isinstance(calls[0]["function"]["arguments"], str)
    assert json.loads(calls[0]["function"]["arguments"]) == {
        "path": "a.txt"}


# --- MCP tool naming ------------------------------------------------------

def test_mcp_tool_names_are_model_safe_and_unique():
    from backend.mcp.bridge import mcp_tool_to_definition
    from backend.mcp.client import MCPTool

    class Client:
        async def call_tool(self, name, arguments):
            from types import SimpleNamespace

            return SimpleNamespace(display_text=name, is_error=False)

    def definition(tool_name, server="myserver"):
        return mcp_tool_to_definition(
            server, MCPTool(name=tool_name, description="x",
                            input_schema={"type": "object",
                                          "properties": {}}), Client())

    names = [definition(n).name for n in (
        "search.web", "fs/read_file", "a" * 80, "search_web",
        "search/web")]
    for name in names:
        assert re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name), name
        assert name.startswith("mcp_"), name
    assert len(set(names)) == len(names), names
    # An already-safe short name keeps its exact registered name.
    assert definition("echo").name == "mcp_myserver_echo"
    # The handler still calls the server's original tool name.
    dotted = definition("search.web")
    assert asyncio.run(dotted.handler()) == "search.web"


# --- Auto model image need ------------------------------------------------

def test_auto_routing_sees_attached_picture():
    from backend.auto_routing import (
        _needs_from_request,
        rank_auto_candidates,
    )

    for messages in (
        [{"role": "user", "content": "what is this?",
          "parts": [{"type": "image", "url": "/api/media/x"}]}],
        [{"role": "user", "content": [
            {"type": "text", "text": "hi"},
            {"type": "image_url",
             "image_url": {"url": "data:image/png;base64,x"}}]}],
        [{"role": "user", "content": "hi",
          "content_parts": [{"type": "input_image",
                             "image_url": "data:x"}]}],
    ):
        needs, _ = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=messages, routing_mode=None)
        assert "chat_image_input" in needs, messages

    candidates = [
        {"id": "cheap::text", "name": "CheapText",
         "provider_id": "cheap",
         "input_price_per_token_usd": 0.000001,
         "output_price_per_token_usd": 0.000001, "capabilities": {}},
        {"id": "vision::see", "name": "Vision",
         "provider_id": "vision",
         "input_price_per_token_usd": 0.001,
         "output_price_per_token_usd": 0.001,
         "capabilities": {"chat_image_input": True, "vision": True}},
    ]
    needs, _ = _needs_from_request(
        reasoning_effort=None, allow_tools=False,
        messages=[{"role": "user", "content": "what is this?",
                   "parts": [{"type": "image",
                              "url": "/api/media/x"}]}],
        routing_mode=None)
    ranked = rank_auto_candidates(
        candidates, "auto/cheap", extra_needs=needs)
    assert ranked["ordered"][0] == "vision::see", ranked
    assert "chat image input" not in ranked["reason"]


# --- chosen-folder CRLF edit + undo ----------------------------------------

def test_crlf_file_edit_and_undo(tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.config import settings
    from backend.tools.builtin import edit_file_handler
    from backend.undo_journal import (
        _restore_file_sync,
        file_snapshot_payload,
    )

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    tool_owner_id.set(None)
    target = tmp_path / "notes.txt"
    target.write_bytes(b"line one\r\nline two\r\n")

    # The model gives LF text (what read_file showed it); the edit
    # must still land and keep the file's CRLF endings.
    result = asyncio.run(edit_file_handler(
        "notes.txt", "line one\nline two", "line 1\nline 2"))
    assert result.get("ok"), result
    assert target.read_bytes() == b"line 1\r\nline 2\r\n"

    # Undo of a CRLF write restores the exact previous bytes
    # instead of refusing with a false "file has changed".
    after = "new one\r\nnew two\r\n"
    target.write_bytes(after.encode())
    payload = file_snapshot_payload(
        target, tmp_path, existed=True,
        previous_content="line one\r\nline two\r\n",
        after_content=after)
    assert payload is not None
    _restore_file_sync(payload)
    assert target.read_bytes() == b"line one\r\nline two\r\n"


def test_read_steps_hit_cap_and_drag_drop_is_verified(
        tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parent))
    import test_raa_f_computer_control as harness

    client, fake = harness._api_client(tmp_path, monkeypatch)
    headers = harness._auth(client)
    harness._enable(client, headers, "per_session")
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})

    from backend.auth import tool_auth_kind, tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from backend.tools.computer_tools import (
        computer_drag_tool,
        computer_screen_tool,
    )
    from sqlalchemy import select

    async def uid():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id))).scalar_one()

    tool_owner_id.set(asyncio.run(uid()))
    tool_auth_kind.set("session")
    try:
        # Dragging onto a Delete target asks every time, even
        # though the dragged item itself is a verified Save.
        fake.element_at = lambda x, y: {
            "label": "Save" if x < 500 else "Delete",
            "password": False}
        drag = asyncio.run(computer_drag_tool.handler(
            x=100, y=100, to_x=900, to_y=100, target_label="Save"))
        assert drag["needs_approval"] is True, drag
        assert not [c for c in fake.calls if c[0] == "drag"]

        # Reads are steps: 8 looks run, the 9th asks to keep
        # going, and approving it lets exactly that look run.
        for i in range(8):
            ok = asyncio.run(computer_screen_tool.handler())
            assert ok["ok"] is True, (i, ok)
        ninth = asyncio.run(computer_screen_tool.handler())
        assert ninth["needs_approval"] is True, ninth
        assert "keep going" in ninth["message"].lower()
        resp = client.post(
            f"/api/computer-control/pending/"
            f"{ninth['approval_id']}/approve", headers=headers)
        assert resp.status_code == 200, resp.text
        ok = asyncio.run(computer_screen_tool.handler(
            approval_id=ninth["approval_id"]))
        assert ok["ok"] is True, ok
    finally:
        tool_owner_id.set(None)
        tool_auth_kind.set(None)
