"""Round AA lane B: agent/tool/MCP loop reliability.

Reproduced before the fix (scripted model + real local MCP server
through ``run_agent``):
- An MCP tool returning only ``structuredContent`` (or an image
  block) came back as ``{"result": ""}`` — an empty success; the
  data silently vanished and the model answered from nothing.
- A schema-invalid tool call (e.g. edit_file with ``old`` instead
  of ``old_text``) still raised an approval card and waited for
  Allow/Deny — in an unattended run that is a full approval-timeout
  stall for a call that could never execute — before the executor
  rejected it. The model could not self-correct until then.

Guards pinned here too: multi-step write/read/edit completes with
visible steps, and a repeating identical call trips the loop
breaker in plain words instead of running forever.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import textwrap
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _resp(calls=None, text=""):
    tc = [{"id": f"c{i}", "type": "function",
           "function": {"name": n, "arguments": json.dumps(a)}}
          for i, (n, a) in enumerate(calls or [])]
    return {"choices": [{"message": {"content": text, "tool_calls": tc},
                         "finish_reason": "tool_calls" if tc else "stop"}],
            "usage": None}


class _Script:
    """Scripted model: each item is one model turn."""

    def __init__(self, seq):
        self.seq = list(seq)

    async def complete_with_tools(self, model, messages, tools):
        return self.seq.pop(0) if self.seq else _resp(text="final")


async def _collect(run):
    from backend.code_agent import resolve_approval

    steps = []
    async for step in run:
        steps.append(step)
        if step.kind == "approval_needed":
            assert resolve_approval(step.approval_id, True)
    return steps


async def _run_async(tmp_path, monkeypatch, seq, **kw):
    from backend.code_agent import run_agent
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    return await _collect(run_agent(
        "task", "mock::x", None, provider_adapter=_Script(seq),
        max_tools_per_turn=0, **kw))


def _run(tmp_path, monkeypatch, seq, **kw):
    return asyncio.run(_run_async(tmp_path, monkeypatch, seq, **kw))


# --- guards: the loop itself ---------------------------------------------

def test_multi_step_write_read_edit_completes_visibly(tmp_path, monkeypatch):
    steps = _run(tmp_path, monkeypatch, [
        _resp([("write_file", {"path": "a.txt", "content": "hello world"})]),
        _resp([("read_file", {"path": "a.txt"})]),
        _resp([("edit_file", {"path": "a.txt", "old_text": "world",
                               "new_text": "Sangam"})]),
        _resp(text="Done editing."),
    ])
    kinds = [s.kind for s in steps]
    assert kinds.count("approval_needed") == 2  # write + edit ask
    assert kinds.count("tool_result") == 3
    assert "answer" in kinds
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "hello Sangam"
    # The edit approval carried a server diff preview.
    edit_approval = [s for s in steps if s.kind == "approval_needed"][-1]
    assert edit_approval.file_change
    assert "Sangam" in edit_approval.file_change["diff"]


def test_repeating_identical_call_trips_breaker_plainly(tmp_path, monkeypatch):
    steps = _run(tmp_path, monkeypatch,
                 [_resp([("read_file", {"path": "a.txt"})])] * 20,
                 max_iterations=20)
    errors = [s.content for s in steps if s.kind == "error"]
    assert errors and "repeating the same step" in errors[-1]
    assert len([s for s in steps if s.kind == "tool_call"]) < 20


# --- defect: approval card for a call that can never run ------------------

def test_invalid_tool_args_never_raise_approval_and_model_recovers(
        tmp_path, monkeypatch):
    (tmp_path / "a.txt").write_text("hello world", encoding="utf-8")
    steps = _run(tmp_path, monkeypatch, [
        # Wrong argument names: schema-invalid, can never execute.
        _resp([("edit_file", {"path": "a.txt", "old": "world",
                               "new": "Sangam"})]),
        # The model self-corrects on the next turn.
        _resp([("edit_file", {"path": "a.txt", "old_text": "world",
                               "new_text": "Sangam"})]),
        _resp(text="Fixed."),
    ])
    approvals = [s for s in steps if s.kind == "approval_needed"]
    # Only the valid edit asks; the invalid one is refused at once.
    assert len(approvals) == 1, [s.content for s in steps]
    results = [s.content for s in steps if s.kind == "tool_result"]
    assert any("old_text" in r for r in results), results
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "hello Sangam"


# --- defect: MCP structured / non-text results dropped --------------------

_MCP_SERVER = textwrap.dedent("""
    import json, sys
    def send(o):
        sys.stdout.write(json.dumps(o) + "\\n"); sys.stdout.flush()
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except Exception:
            continue
        mid, method = msg.get("id"), msg.get("method")
        params = msg.get("params") or {}
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": "2024-11-05", "capabilities": {},
                "serverInfo": {"name": "fake", "version": "1"}}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": [
                {"name": n, "description": n,
                 "inputSchema": {"type": "object",
                                 "properties": {"text": {"type": "string"}},
                                 "required": ["text"]}}
                for n in ["echo", "structured", "image", "fail"]]}})
        elif method == "tools/call":
            name = params.get("name")
            if name == "echo":
                send({"jsonrpc": "2.0", "id": mid, "result": {"content": [
                    {"type": "text", "text": "echo:hi"}]}})
            elif name == "structured":
                send({"jsonrpc": "2.0", "id": mid, "result": {
                    "content": [],
                    "structuredContent": {"temperature": 21,
                                          "city": "Durgapur"}}})
            elif name == "image":
                send({"jsonrpc": "2.0", "id": mid, "result": {"content": [
                    {"type": "image", "data": "aGVsbG8=",
                     "mimeType": "image/png"}]}})
            elif name == "fail":
                send({"jsonrpc": "2.0", "id": mid, "result": {
                    "content": [{"type": "text", "text": "boom inside"}],
                    "isError": True}})
    """)


def test_mcp_structured_and_image_results_are_not_empty_success(
        tmp_path, monkeypatch):
    from backend.mcp.bridge import (
        MCPServerConfig,
        register_mcp_server,
        unregister_mcp_server,
    )

    server = tmp_path / "fake_mcp.py"
    server.write_text(_MCP_SERVER, encoding="utf-8")

    async def main():
        count = await register_mcp_server(MCPServerConfig(
            name="raab", command=[sys.executable, str(server)],
            enabled=True))
        assert count == 4
        try:
            out = {}
            for tool in ("echo", "structured", "image", "fail"):
                steps = await _run_async(tmp_path, monkeypatch, [
                    _resp([(f"mcp_raab_{tool}", {"text": "hi"})]),
                    _resp(text="done"),
                ], include_dynamic_tools=True)
                # Born-off/ask floor: every MCP call asked first.
                assert any(s.kind == "approval_needed" for s in steps)
                out[tool] = [s.content for s in steps
                             if s.kind == "tool_result"]
            return out
        finally:
            await unregister_mcp_server("raab")

    out = asyncio.run(main())
    assert any("echo:hi" in r for r in out["echo"]), out
    # Structured data reaches the model/user, not an empty success.
    assert any("21" in r and "Durgapur" in r for r in out["structured"]), out
    # An image block is described honestly, never "" and no raw base64.
    assert any("image" in r.lower() for r in out["image"]), out
    assert not any("aGVsbG8=" in r for r in out["image"]), out
    assert any("boom inside" in r for r in out["fail"]), out


def test_mcp_invalid_args_never_raise_approval(tmp_path, monkeypatch):
    from backend.mcp.bridge import (
        MCPServerConfig,
        register_mcp_server,
        unregister_mcp_server,
    )

    server = tmp_path / "fake_mcp.py"
    server.write_text(_MCP_SERVER, encoding="utf-8")

    async def main():
        await register_mcp_server(MCPServerConfig(
            name="raab2", command=[sys.executable, str(server)],
            enabled=True))
        try:
            return await _run_async(tmp_path, monkeypatch, [
                _resp([("mcp_raab2_echo", {})]),  # required text missing
                _resp(text="done"),
            ], include_dynamic_tools=True)
        finally:
            await unregister_mcp_server("raab2")

    steps = asyncio.run(main())
    assert not any(s.kind == "approval_needed" for s in steps), \
        [s.content for s in steps]
    assert any("text" in s.content for s in steps
               if s.kind == "tool_result")
