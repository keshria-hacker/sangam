"""Round AC lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Chat: a dynamic MCP/OpenAPI tool that is not read-only
  (``mcp_db_drop_table``, ``mcp_fs_write_file``) ran unasked in
  chat — the SB-07 per-call ask existed in the agent loop but
  not the chat gate, and a spoken yes could decide it too.
- MCP: servers ``a_b`` tool ``c`` and ``a`` tool ``b_c`` both
  registered as ``mcp_a_b_c``; the second silently replaced the
  first and unregistering one removed the other's tool. A junk
  ``inputSchema`` (properties not an object, required not a list
  of names) was passed to model APIs verbatim, breaking the
  whole tool list.
- Browser: clicks on Delete/Pay/Buy/Publish controls were not
  consequential, so no review-then-confirm gate applied.
- Restore: an agent approval policy spelled ``never`` /
  `` Automatic `` (both read as automatic by the policy gate)
  survived quarantine, which only reset exact ``automatic``.
- Auto model: NaN/inf prices, latency or quota produced NaN
  scores and invalid JSON in the routing decision.
- Computer: ``control``+W/X/Q slipped the key floor (only
  ``ctrl`` was judged), F5 / Ctrl+R reload (form resubmit) and
  typing a lone space (activates the focused button) and a
  middle click rode a session scope.
- Files: ``list_files`` walked a tree without a scan bound when
  entries were dropped/truncated late.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _register(name, *, safety="caution", read_only=False):
    from backend.tools.registry import registry
    from backend.tools.schemas import ToolDefinition

    async def _handler(**kwargs):
        return "ok"

    registry.register(ToolDefinition(
        name=name, description="test", parameters={
            "type": "object", "properties": {}},
        handler=_handler, safety_level=safety,
        read_only=read_only,
        requires_confirmation=(safety == "destructive")))
    return registry


# --- chat / voice dynamic-tool floor --------------------------------

def test_chat_dynamic_non_readonly_asks(monkeypatch):
    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "0.01")
    registry = _register("mcp_db_drop_table")
    try:
        from backend.providers import _chat_approval

        call = SimpleNamespace(name="mcp_db_drop_table",
                               arguments={}, id="1")
        # No approval arrives, so the gate must refuse, not run.
        assert asyncio.run(_chat_approval(
            call, db=None, user_id="u1")) is False
        # An unregistered dynamic name fails closed too.
        call = SimpleNamespace(name="api_x_update_thing",
                               arguments={}, id="2")
        assert asyncio.run(_chat_approval(
            call, db=None, user_id="u1")) is False
    finally:
        registry.unregister("mcp_db_drop_table")


def test_chat_dynamic_allow_always_never_covers(monkeypatch):
    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "0.01")
    registry = _register("mcp_fs_write_file")

    async def _choice(db, user_id, tool):
        return "allow_always"

    monkeypatch.setattr(
        "backend.permission_policy.load_tool_choice", _choice)
    try:
        from backend.providers import _chat_approval

        call = SimpleNamespace(name="mcp_fs_write_file",
                               arguments={}, id="1")
        assert asyncio.run(_chat_approval(
            call, db=object(), user_id="u1")) is False
    finally:
        registry.unregister("mcp_fs_write_file")


def test_chat_dynamic_safe_readonly_runs_and_voice_tap_only():
    registry = _register("mcp_x_list_things", safety="safe",
                         read_only=True)
    registry2 = _register("mcp_x_write_thing")
    try:
        from backend.providers import _chat_approval
        from backend.voice.session import is_sensitive_tool

        call = SimpleNamespace(name="mcp_x_list_things",
                               arguments={}, id="1")
        assert asyncio.run(_chat_approval(
            call, db=None, user_id="u1")) is True
        # A spoken yes must not decide a non-read-only dynamic
        # tool; a safe read-only one stays voice-approvable.
        assert is_sensitive_tool("mcp_x_write_thing") is True
        assert is_sensitive_tool("api_x_update_thing") is True
        assert is_sensitive_tool("mcp_x_list_things") is False
    finally:
        registry.unregister("mcp_x_list_things")
        registry2.unregister("mcp_x_write_thing")


# --- MCP registration ------------------------------------------------

def test_mcp_cross_server_name_collision(monkeypatch):
    from backend.mcp import bridge
    from backend.mcp.client import MCPTool
    from backend.tools.registry import registry

    tools_by_command = {
        ("srv1",): [MCPTool(name="c", description="one",
                            input_schema={})],
        ("srv2",): [MCPTool(name="b_c", description="two",
                            input_schema={})],
    }
    calls = []

    class FakeClient:
        def __init__(self, command=None, **kwargs):
            self.command = tuple(command or ())

        async def connect(self):
            pass

        async def list_tools(self):
            return tools_by_command[self.command]

        async def call_tool(self, name, arguments):
            calls.append((self.command, name))
            return SimpleNamespace(
                display_text=f"{self.command}:{name}",
                is_error=False)

        async def close(self):
            pass

    monkeypatch.setattr(bridge, "MCPClient", FakeClient)

    async def main():
        n1 = await bridge.register_mcp_server(bridge.MCPServerConfig(
            name="a_b", command=["srv1"], enabled=True))
        n2 = await bridge.register_mcp_server(bridge.MCPServerConfig(
            name="a", command=["srv2"], enabled=True))
        assert (n1, n2) == (1, 1)
        names1 = list(bridge._registered_tools["a_b"])
        names2 = list(bridge._registered_tools["a"])
        assert names1 != names2, (names1, names2)
        for name in names1 + names2:
            definition = registry.get(name)
            assert definition is not None
            await definition.handler()
        assert calls == [(("srv1",), "c"), (("srv2",), "b_c")]
        await bridge.unregister_mcp_server("a_b")
        # The other server's tool survives.
        assert registry.get(names2[0]) is not None
        await bridge.unregister_mcp_server("a")

    asyncio.run(main())


def test_mcp_junk_schema_is_cleaned():
    from backend.mcp.bridge import mcp_tool_to_definition
    from backend.mcp.client import MCPTool

    class Client:
        async def call_tool(self, name, arguments):
            raise AssertionError

    tool = MCPTool(
        name="do_thing", description="d",
        input_schema={
            "properties": {
                "x": "junk",
                "y": {"type": "string"},
                "z": {"type": "object", "properties": []},
            },
            "required": ["y", 1, None, "missing"],
            "additionalProperties": "junk",
        })
    definition = mcp_tool_to_definition("srv", tool, Client())
    params = definition.parameters
    assert params["type"] == "object"
    assert params["properties"]["x"] == {}
    assert params["properties"]["y"] == {"type": "string"}
    assert params["properties"]["z"]["properties"] == {}
    assert params["required"] == ["y"]
    assert "additionalProperties" not in params
    json.dumps(params, allow_nan=False)

    tool2 = MCPTool(name="do2", description="d",
                    input_schema={"properties": "junk",
                                  "required": "x"})
    params2 = mcp_tool_to_definition("srv", tool2, Client()).parameters
    assert params2 == {"type": "object", "properties": {}}


# --- browser consequential clicks ------------------------------------

def test_browser_delete_pay_buy_publish_clicks_are_consequential():
    from backend.browser_agent import consequential_action

    for selector, purpose in (
            ("#delete-account", "form"),
            ("#remove-item", "form"),
            ("#pay", "purchase"),
            ("#buy", "purchase"),
            ("#publish-post", "form"),
            ("button[name=delete]", "form")):
        hit = consequential_action(
            {"action": "click", "selector": selector})
        assert hit is not None, selector
        assert hit["purpose"] == purpose, selector
    for name in ("Delete account", "Pay", "Buy", "Publish"):
        hit = consequential_action(
            {"action": "click",
             "a11y": {"role": "button", "name": name}})
        assert hit is not None, name
    # Ordinary clicks stay ordinary (incl. the message list).
    for selector in ("#menu", ".nav-link", "button.next",
                     "#message-list", "#profile", "#payment-methods",
                     "#deleted-items", "a[href='/about']"):
        assert consequential_action(
            {"action": "click", "selector": selector}) is None, selector


# --- restore quarantine ----------------------------------------------

def test_restore_quarantine_automatic_spellings(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db = tmp_path / "restore.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE custom_agents (id TEXT, approval_policy TEXT, "
        "mcp_enabled INTEGER, share_token TEXT, "
        "share_visibility TEXT, share_expires_at TEXT)")
    rows = [("1", "automatic"), ("2", " Automatic "), ("3", "never"),
            ("4", "auto"), ("5", "never ask"), ("6", "always_ask"),
            ("7", "default"), ("8", "read_only")]
    conn.executemany(
        "INSERT INTO custom_agents VALUES (?, ?, 0, NULL, "
        "'private', NULL)", rows)
    conn.commit()
    conn.close()
    counts = quarantine_authority_db(db)
    conn = sqlite3.connect(db)
    got = dict(conn.execute(
        "SELECT id, approval_policy FROM custom_agents"))
    conn.close()
    assert got == {"1": "default", "2": "default", "3": "default",
                   "4": "default", "5": "default",
                   "6": "always_ask", "7": "default",
                   "8": "read_only"}
    assert counts["agents_automatic_reset"] == 5


# --- auto model finite numbers ---------------------------------------

def test_auto_routing_ignores_nonfinite_numbers():
    from backend.auto_routing import rank_auto_candidates

    def cand(model, provider, price):
        return {"id": f"{provider}::{model}",
                "provider_id": provider,
                "input_price_per_token_usd": price,
                "output_price_per_token_usd": 0,
                "capabilities": {}}

    result = rank_auto_candidates(
        [cand("good", "x", 1e-6), cand("nan", "y", float("nan")),
         cand("inf", "z", float("inf"))],
        "auto/cheap",
        stats={"x::good": {"avg_duration_ms": float("nan")}},
        quota={"x": {"remaining_fraction": float("nan"),
                     "known": True}})
    assert result["ordered"][0] == "x::good"
    by_model = {row["model"]: row for row in result["scores"]}
    assert by_model["y::nan"]["estimated_cost_usd"] is None
    assert by_model["z::inf"]["estimated_cost_usd"] is None
    assert by_model["x::good"]["avg_duration_ms"] is None
    assert by_model["x::good"]["quota_remaining_fraction"] is None
    json.dumps(result, allow_nan=False)


# --- computer control floors ------------------------------------------

def test_computer_key_aliases_reload_and_space_type():
    from backend.computer_control import detect_floor

    assert detect_floor("keys", {"keys": ["control", "w"]})
    assert detect_floor("keys", {"keys": ["control", "x"]})
    assert detect_floor("keys", {"keys": ["control", "q"]})
    assert detect_floor("keys", {"keys": ["return"]})
    assert detect_floor("keys", {"keys": ["del"]})
    assert detect_floor("keys", {"keys": ["f5"]})
    assert detect_floor("keys", {"keys": ["ctrl", "r"]})
    assert detect_floor("keys", {"keys": ["ctrl", "s"]}) is None
    assert detect_floor("type", {"text": " "})
    assert detect_floor("type", {"text": "hello world"}) is None
    assert detect_floor(
        "click", {"target_label": "Notes", "button": "middle"})
    assert detect_floor(
        "click", {"target_label": "Notes", "button": "left"}) is None


# --- file listing scan bound ------------------------------------------

def test_list_files_scan_is_bounded(tmp_path, monkeypatch):
    from backend.tools import builtin

    for i in range(40):
        (tmp_path / f"f{i:02d}.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(builtin, "_LIST_SCAN_CAP", 10)
    result = builtin._list_files_sync(
        tmp_path, ".", "*", tmp_path)
    assert result["truncated"] is True
    assert len(result["files"]) <= 10
