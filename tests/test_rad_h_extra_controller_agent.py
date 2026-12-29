"""Round AD lane H extra: controller/agent/MCP/model/file deep pass.

Reproduced before the fix (mock/local, no live provider):
- Controller: "End task" / "Kill process" / "Uninstall" / "Close" /
  "Shut down" clicks, Ctrl+Esc (Start menu) and Ctrl+Shift+Esc
  (Task Manager), and opening taskmgr / services.msc / appwiz.cpl
  all rode a session scope — none hit the never-Always floor or a
  refusal. Re-enabling / switching approval mode bumped the
  generation but left the old pending approvals listed and
  approvable, yet unusable (consumption then refused them).
- Agent loop: one weak-model response could carry any number of
  tool calls; max_iterations bounds rounds, not calls, so a single
  reply executed e.g. 51+ calls (distinct args dodge the loop
  detector) with no bound.
- MCP enable: download pinning judged only the FIRST spec —
  ``npx -p pinned@1 -p evil cmd``, ``uvx --with extra==1 evil``
  (main package unpinned) and a custom registry/index all passed,
  so unapproved code could download under a "pinned" approval.
- MCP call/disconnect: disconnect was by global server name, so
  disabling/deleting one account's same-named (even disabled) row
  disconnected another account's — or the env-configured —
  server; enabling could silently replace the env server.
- Auto model: a provider quota reset_at in milliseconds (or any
  absurd epoch) crashed ranking with OverflowError; junk combo
  rows (NaN fraction/cost, string remaining, bool window) crashed
  or mis-ordered combo strategies.
- Files: write_file over a >1M-char previous file silently had no
  undo (snapshot cap) with no note, and over a binary/large
  previous file showed a fake all-additions diff.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --- controller floors / refusals ------------------------------------

def test_controller_destructive_labels_ask_every_time():
    from backend.computer_control import detect_floor

    for label in ("End task", "Terminate", "Uninstall",
                  "Close", "Close window", "Quit", "Exit app",
                  "Shut down", "Restart", "Sign out", "Log out",
                  "Disable", "Turn off", "Cancel subscription",
                  "DeleteAccount", "deleteaccount"):
        assert detect_floor(
            "click", {"target_label": label}) == "delete", label
    assert detect_floor("click", {"target_label": "Kill process"}) == "publish"
    for label in ("Save", "Open", "Search", "Next page"):
        assert detect_floor(
            "click", {"target_label": label}) is None, label


def test_controller_system_keys_and_apps():
    from backend.computer_control import detect_floor, detect_refusal

    # Ctrl+Esc is the Start menu (the refused Windows key by
    # another spelling); Ctrl+Shift+Esc is Task Manager.
    assert detect_floor("keys", {"keys": ["ctrl", "esc"]})
    assert detect_floor("keys", {"keys": ["control", "escape"]})
    assert detect_floor("keys", {"keys": ["ctrl", "shift", "esc"]})
    assert detect_floor("keys", {"keys": ["alt", "tab"]})
    assert detect_floor("keys", {"keys": ["ctrl", "s"]}) is None
    for app in ("taskmgr", "taskmgr.exe", "services.msc",
                "appwiz.cpl", "mmc", "msconfig", "control",
                "devmgmt.msc", "shutdown", "evil.bat", "setup.msi"):
        assert detect_refusal("open_app", {"app": app}), app
    assert detect_refusal("open_app", {"app": "notepad"}) is None
    # Bringing Task Manager forward is refused like a terminal.
    assert detect_refusal("click", {"target_label": "OK"},
                          "Task Manager")


def test_controller_reenable_cancels_stale_pending(monkeypatch):
    from backend import computer_control as cc
    from backend.computer_control_models import (
        ComputerControlAudit,
        ComputerControlPending,
        ComputerControlState,
    )
    from backend.database import Base
    from backend.models import User
    from sqlalchemy.ext.asyncio import (
        async_sessionmaker,
        create_async_engine,
    )

    async def main():
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync: Base.metadata.create_all(
                    sync, tables=[
                        User.__table__,
                        ComputerControlState.__table__,
                        ComputerControlPending.__table__,
                        ComputerControlAudit.__table__]))
        maker = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(cc, "AsyncSessionLocal", maker)
        monkeypatch.setattr(cc, "get_backend", lambda: SimpleNamespace(
            available=True, name="fake", unavailable_reason=""))
        await cc.set_settings("u1", enabled=True,
                              approval_mode="per_action",
                              auth_kind="session")
        async with maker() as db:
            db.add(ComputerControlPending(
                id="pend1", user_id="u1", action="type",
                action_hash="h", summary="Type 3 characters: 'abc'",
                floor_kind="", generation=1, status="pending",
                expires_at=cc._now().replace(year=2099)))
            await db.commit()
        assert len(await cc.list_pending("u1")) == 1
        # Switching mode bumps the generation; the old approval can
        # never be consumed, so it must not stay listed/approvable
        # (and its typed preview must be scrubbed).
        await cc.set_settings("u1", enabled=True,
                              approval_mode="per_session",
                              auth_kind="session")
        assert await cc.list_pending("u1") == []
        decided = await cc.decide_pending(
            "u1", "pend1", approve=True, auth_kind="session")
        assert decided["ok"] is False
        async with maker() as db:
            row = await db.get(ComputerControlPending, "pend1")
            assert row.status == "cancelled"
            assert "abc" not in row.summary
        await engine.dispose()

    asyncio.run(main())


# --- agent loop: bounded calls per response ---------------------------

def test_agent_loop_bounds_tool_calls_per_response(tmp_path, monkeypatch):
    from backend.code_agent import run_agent
    from backend.config import settings

    for i in range(51):
        (tmp_path / f"f{i}.txt").write_text(f"content {i}", encoding="utf-8")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    calls = [{"id": f"c{i}", "type": "function",
              "function": {"name": "read_file",
                           "arguments": json.dumps(
                               {"path": f"f{i}.txt"})}}
             for i in range(51)]
    seq = [
        {"choices": [{"message": {"content": "",
                                  "tool_calls": calls},
                      "finish_reason": "tool_calls"}],
         "usage": None},
        {"choices": [{"message": {"content": "done",
                                  "tool_calls": []},
                      "finish_reason": "stop"}],
         "usage": None},
    ]
    seen = []

    class Script:
        async def complete_with_tools(self, model, messages, tools):
            seen.append(json.loads(json.dumps(messages)))
            return seq.pop(0)

    async def main():
        return [step async for step in run_agent(
            "read everything", "mock::x", None,
            provider_adapter=Script(), max_tools_per_turn=0)]

    steps = asyncio.run(main())
    # Nothing from the oversized batch ran; the run told the model
    # plainly and every call id got a not-run tool reply (strict
    # providers reject orphan tool_calls), then it could finish.
    assert not [s for s in steps if s.kind == "tool_result"
                and "content" in s.content], steps
    assert any(s.kind == "error" and "50" in s.content
               for s in steps), steps
    tool_replies = [m for m in seen[1] if m["role"] == "tool"]
    assert len(tool_replies) == 51
    assert all("not" in m["content"].lower()
               for m in tool_replies)
    assert steps[-1].kind == "answer"


# --- MCP download pinning: every spec, no custom source ---------------

def test_mcp_every_download_spec_must_be_pinned():
    import pytest
    from backend.mcp_catalogue import validate_command

    for bad in (
            ["npx", "-p", "pinned@1.0.0", "-p", "evil", "cmd"],
            ["npx", "--package=pinned@1.0.0", "--package=evil", "cmd"],
            ["uvx", "--with", "extra==1.0", "evil"],
            ["uvx", "--with=extra==1.0", "evil"],
            ["uvx", "--from", "pkg==1.0", "--with", "evil", "tool"],
            ["uvx", "--with", "evil", "--from", "pkg==1.0", "tool"],
            ["npx", "--registry", "https://evil.example",
             "pinned@1.0.0"],
            ["uvx", "--index-url", "https://evil.example",
             "pkg==1.0"],
            ["uvx", "--extra-index-url=https://evil.example",
             "pkg==1.0"]):
        with pytest.raises(ValueError):
            validate_command(bad)
    for good in (
            ["npx", "-y", "some-server@1.2.3"],
            ["npx", "-p", "pinned@1.0.0", "-p", "other@2.0.0", "cmd"],
            ["uvx", "--with", "extra==1.0", "pkg==2.0"],
            ["uvx", "--from", "pkg==1.0", "tool"],
            ["uvx", "pkg==1.0", "--with", "tool-arg-not-a-download"],
            ["python", "server.py"]):
        assert validate_command(good), good


def test_mcp_approval_target_lists_every_download():
    from backend.mcp_catalogue import approval_target
    from backend.mcp_catalogue_models import McpServerRow

    row = McpServerRow(
        id="mcp-1", user_id="u1", name="multi", catalogue_id="",
        transport="stdio",
        command_json=json.dumps(
            ["npx", "-p", "pinned@1.0.0", "-p", "evil", "cmd"]),
        url="", enabled=False)
    target = approval_target(row)
    assert "pinned@1.0.0" in target
    assert "evil" in target
    assert "UNPINNED" in target


# --- MCP disconnect ownership ------------------------------------------

def test_mcp_disconnect_only_own_server(monkeypatch):
    from backend.mcp import bridge
    from backend.mcp.client import MCPTool
    from backend.tools.registry import registry

    class FakeClient:
        def __init__(self, command=None, **kwargs):
            self.closed = False

        async def connect(self):
            pass

        async def list_tools(self):
            return [MCPTool(name="echo", description="x",
                            input_schema={})]

        async def call_tool(self, name, arguments):
            return SimpleNamespace(display_text="ok", is_error=False)

        async def close(self):
            self.closed = True

    monkeypatch.setattr(bridge, "MCPClient", FakeClient)

    async def main():
        from backend.mcp_catalogue import disconnect_row

        # Env-configured server (no owner row) named "shared".
        await bridge.register_mcp_server(bridge.MCPServerConfig(
            name="shared", command=["srv"], enabled=True))
        assert registry.get("mcp_shared_echo") is not None

        class FakeDb:
            async def commit(self):
                pass

            async def scalar(self, *_a):
                return None

        other_row = SimpleNamespace(
            id="row-other", user_id="u2", name="shared",
            last_status="connected", tool_count=1)
        # Another account disabling its same-named row must not
        # disconnect the env server.
        await disconnect_row(FakeDb(), other_row)
        assert registry.get("mcp_shared_echo") is not None
        assert "shared" in bridge._clients

        # Enabling that row must not silently replace it either.
        from backend.mcp_catalogue import connect_row

        try:
            await connect_row(FakeDb(), other_row)
        except ValueError:
            pass
        else:
            raise AssertionError("connect replaced env server")
        assert registry.get("mcp_shared_echo") is not None

        # The owning row disconnects its own server.
        await bridge.unregister_mcp_server("shared")
        await bridge.register_mcp_server(
            bridge.MCPServerConfig(
                name="shared", command=["srv"], enabled=True),
            owner_key="row-other")
        await disconnect_row(FakeDb(), other_row)
        assert registry.get("mcp_shared_echo") is None
        assert "shared" not in bridge._clients

    try:
        asyncio.run(main())
    finally:
        asyncio.run(bridge.shutdown_mcp_servers())
        if registry.get("mcp_shared_echo") is not None:
            registry.unregister("mcp_shared_echo")


# --- Auto model junk numbers --------------------------------------------

def test_auto_absurd_quota_reset_does_not_crash():
    from backend.auto_routing import rank_auto_candidates

    candidates = [{
        "id": "a::m", "name": "M", "provider_id": "a",
        "input_price_per_token_usd": 1e-6,
        "output_price_per_token_usd": 1e-6, "capabilities": {}}]
    for reset in (1e20, 1_700_000_000_000, -5, float("inf"), True):
        ranked = rank_auto_candidates(candidates, quota={"a": {
            "known": True, "remaining_fraction": 0.5,
            "reset_at": reset}})
        assert ranked["ordered"] == ["a::m"], reset
        assert "resetting at" not in ranked["reason"], reset
        json.dumps(ranked)  # decision stays valid JSON


def test_combo_junk_rows_do_not_crash_or_win():
    from backend.auto_routing import order_combo_steps

    rows = [
        {"model": "a::1", "estimated_cost_usd": float("nan"),
         "quota_remaining_fraction": float("nan"),
         "quota_remaining": "lots", "quota_reset_at": True,
         "context_window": True},
        {"model": "b::2", "estimated_cost_usd": 0.01,
         "quota_remaining_fraction": 0.5, "quota_remaining": 10,
         "quota_reset_at": 1_900_000_000, "context_window": 8000},
    ]
    for strategy in ("weighted", "headroom", "quota-weighted",
                     "fill-first", "reset-aware", "cost-optimized",
                     "context-optimized", "least-used", "p2c", "auto"):
        ordered = order_combo_steps(
            [dict(r) for r in rows], strategy,
            state={"usage": {"a::1": "many"}, "cursor": "x"})
        assert {r["model"] for r in ordered} == {"a::1", "b::2"}, \
            strategy
    # Known cost / known quota / known window beat junk.
    assert order_combo_steps(
        [dict(r) for r in rows], "cost-optimized")[0]["model"] == "b::2"
    assert order_combo_steps(
        [dict(r) for r in rows], "headroom")[0]["model"] == "b::2"
    assert order_combo_steps(
        [dict(r) for r in rows],
        "context-optimized")[0]["model"] == "b::2"


# --- file write undo / diff honesty --------------------------------------

def test_write_file_undo_and_diff_honesty(tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.config import settings
    from backend.tools.builtin import write_file_handler

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    tool_owner_id.set("u1")
    try:
        # Previous text past the 1M-char snapshot cap: no undo,
        # and the result must say so (not silently omit it).
        (tmp_path / "big.txt").write_text("x" * 1_000_001, encoding="utf-8")
        result = asyncio.run(write_file_handler("big.txt", "y"))
        assert result["ok"] is True
        assert "undo_journal_id" not in result
        assert result.get("undo_available") is False, result.keys()
        assert "undo" in result.get("note", "").lower()

        # Binary previous content: no fake all-additions diff.
        (tmp_path / "bin.dat").write_bytes(b"\xff\xfe" * 100)
        result = asyncio.run(write_file_handler("bin.dat", "hello\n"))
        assert result["ok"] is True
        assert result["diff"] == "", result["diff"]
        assert result.get("undo_available") is False
    finally:
        tool_owner_id.set(None)
