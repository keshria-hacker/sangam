"""Round AE lane A: controller/agent/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Computer: ``control``+``alt``+``del`` slipped the absolute
  Ctrl+Alt+Delete refusal (only the exact spellings were judged,
  while the platform presses the aliases as the same keys), and
  Ctrl+F4 (close document, the Ctrl+W twin) rode a session scope.
- MCP: a server description of any size (the line cap is 8 MiB)
  was registered verbatim and rode every model request and the
  tool-selection embedding cache; a server that connected but
  failed tools/list leaked its subprocess (never closed).
- File: editing a file over the 1M-char undo snapshot cap
  silently had no undo — write_file says so plainly, edit_file
  did not.
- Agent import: the dry-run preview showed ``automatic``
  approval with no warning, though import/restore downgrade it
  to default; an infinite cost budget imported as the $100 cap
  and ``max_steps: true`` as 1 step.
- Auto model: a quota fraction of 5 (500% remaining) and
  negative/bool run counts rode the routing decision verbatim.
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


# --- computer control floors ------------------------------------------

def test_computer_ctrl_alt_delete_alias_spellings_refused():
    from backend.computer_control import _validate, detect_floor

    class Backend:
        def screen_size(self):
            return (1920, 1080)

    for keys in (["ctrl", "alt", "delete"],
                 ["control", "alt", "del"],
                 ["control", "alt", "delete"],
                 ["ctrl", "alt", "del"]):
        refusal = _validate("keys", {"keys": keys}, Backend())
        assert refusal and "Ctrl+Alt+Delete" in refusal, keys
    # Ctrl+F4 closes the document exactly like Ctrl+W: asks
    # every time, never a session scope.
    assert detect_floor("keys", {"keys": ["ctrl", "f4"]})
    assert detect_floor("keys", {"keys": ["control", "f4"]})
    # Ordinary keys stay session-scoped.
    assert detect_floor("keys", {"keys": ["ctrl", "s"]}) is None
    assert _validate("keys", {"keys": ["ctrl", "s"]},
                     Backend()) is None


# --- MCP description bound + failed-connect cleanup -------------------

def test_mcp_huge_description_is_bounded():
    from backend.mcp.bridge import mcp_tool_to_definition
    from backend.mcp.client import MCPTool

    class Client:
        async def call_tool(self, name, arguments):
            raise AssertionError

    tool = MCPTool(name="x", description="A" * 500_000,
                   input_schema={})
    definition = mcp_tool_to_definition("srv", tool, Client())
    assert len(definition.description) <= 2100
    assert definition.description.startswith("A" * 100)
    # An ordinary description is kept whole.
    tool2 = MCPTool(name="y", description="Echo some text",
                    input_schema={})
    assert mcp_tool_to_definition(
        "srv", tool2, Client()).description == "Echo some text"


def test_mcp_failed_list_tools_closes_client(monkeypatch):
    from backend.mcp import bridge

    closed = []

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def connect(self):
            pass

        async def list_tools(self):
            raise RuntimeError("boom")

        async def close(self):
            closed.append(True)

    monkeypatch.setattr(bridge, "MCPClient", FakeClient)

    async def main():
        try:
            await bridge.register_mcp_server(bridge.MCPServerConfig(
                name="leaky", command=["srv"], enabled=True))
        except RuntimeError:
            pass
        else:  # pragma: no cover - the failure must surface
            raise AssertionError("register should have raised")
        assert closed == [True]
        assert "leaky" not in bridge._clients
        assert "leaky" not in bridge._registered_tools

    asyncio.run(main())


# --- file edit undo honesty --------------------------------------------

def test_edit_large_file_says_undo_unavailable(tmp_path, monkeypatch):
    from backend.tools import builtin

    target = tmp_path / "big.txt"
    target.write_text("x" * 1_100_000 + "\nneedle\n",
                      encoding="utf-8")

    class Resolved:
        pass

    resolved = Resolved()
    resolved.target = target
    resolved.root = tmp_path

    async def fake_resolve(path, *, write):
        return resolved, None

    monkeypatch.setattr(builtin, "_resolve_tool_target", fake_resolve)
    result = asyncio.run(builtin.edit_file_handler(
        "big.txt", "needle", "found"))
    assert result.get("ok") is True
    assert result.get("undo_available") is False
    assert "undo" in str(result.get("note") or "").lower()
    assert "found" in target.read_text(encoding="utf-8")


# --- agent bundle import honesty ----------------------------------------

def test_bundle_automatic_warns_and_junk_numbers_default():
    from backend.agent_depth import validate_bundle

    clean, report = validate_bundle(
        {"agent": {"name": "A", "approval_policy": "automatic",
                   "cost_budget": float("inf"), "max_steps": True,
                   "mcp_enabled": True}},
        {"read_file"})
    assert clean is not None
    # The preview must say automatic will not survive import —
    # import/restore downgrade it to the usual choice.
    assert any("automatic" in w.lower() or "without asking" in w
               for w in report["warnings"]), report["warnings"]
    # Junk numbers degrade to defaults, never to a $100 budget
    # or a 1-step agent.
    assert clean["cost_budget"] == 0.0
    assert clean["max_steps"] == 8
    clean2, _ = validate_bundle(
        {"agent": {"name": "B", "cost_budget": True,
                   "max_steps": 12}},
        {"read_file"})
    assert clean2["cost_budget"] == 0.0
    assert clean2["max_steps"] == 12


# --- auto model quota/runs sanity ---------------------------------------

def test_auto_quota_fraction_and_runs_are_sane():
    from backend.auto_routing import rank_auto_candidates

    def cand(model, provider):
        return {"id": f"{provider}::{model}",
                "provider_id": provider,
                "input_price_per_token_usd": 0,
                "output_price_per_token_usd": 0,
                "capabilities": {}}

    result = rank_auto_candidates(
        [cand("a", "x"), cand("b", "y")], "auto",
        stats={"x::a": {"runs": -5}, "y::b": {"runs": True}},
        quota={"x": {"remaining_fraction": 5, "known": True},
               "y": {"remaining_fraction": 0.5, "known": True}})
    by_model = {row["model"]: row for row in result["scores"]}
    assert by_model["x::a"]["quota_remaining_fraction"] == 1.0
    assert by_model["x::a"]["runs"] == 0
    assert by_model["y::b"]["runs"] == 0
    assert by_model["y::b"]["quota_remaining_fraction"] == 0.5
