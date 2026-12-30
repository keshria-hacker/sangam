"""agent_mcp.py — expose one Sangam agent as an MCP server (P3-33).

Langflow (#26, MIT, ADAPT) ships "deploy as MCP server": an agent's
tools become callable from Claude Desktop / other MCP clients. This
module is the Sangam-native version of that slice, written from the
MCP protocol shape — no Langflow code is vendored.

What it is
----------
* One MCP endpoint per agent (``/mcp/agents/{agent_id}``, Streamable
  HTTP, stateless): the ``initialize`` handshake, ``tools/list`` and
  ``tools/call`` as JSON-RPC 2.0 over a single POST. Resources and
  prompts are NOT advertised (a follow-up, not this batch).
* The exposed tools are exactly the agent's own tools: the frozen
  P3-21 ``TurnContract`` (offered = allowed ∩ registered) decides
  both what ``tools/list`` returns and what ``tools/call`` may run.
  A tool outside the contract is never listed and never executed —
  the call is refused before any run starts, with no substitution.
* A ``tools/call`` runs through the agent-run machinery, not around
  it: the same ``AgentToolRegistry`` + executor the ``run_agent``
  loop uses, under a durable ``agent-mcp`` run record, with the call
  claimed/completed in the P3-3 tool-call journal. The journal entry
  and the run title both identify the caller as MCP (tool-call id
  ``mcp-<hex>``, run title ``MCP (<client>) · <agent> · <tool>``).
* Auth is Sangam's own auth (``get_current_user`` on the route);
  there is no new credential type and no anonymous access. A
  disabled agent (``mcp_enabled`` off) is indistinguishable from a
  missing one: 404, no run started.
* SB-07 policy gate: ``tools/call`` evaluates the agent's own
  ``approval_policy`` per call through ``RiskPolicy.evaluate``
  (stored per-tool choice included) — the same gate the agent loop
  uses, never a bypass around it. A deny refuses before any run; an
  ask (ask-tier, always_ask, the never-Always floor, and any
  destructive/confirm-tier tool, which asks per call even under
  ``automatic``) waits on the owner's approval gate with a durable
  approval row, and a timeout/denial executes nothing. A
  ``read_only`` agent refuses every non-read-only tool outright.

No model call happens here: ``tools/call`` invokes the named tool
directly with the client's arguments. The agent's system prompt is
what the MCP client sees in the tool descriptions' context — the
prompt itself is not executed by this module; a client that wants
the agent to *decide* which tool to call drives that with its own
model and calls the tools it chooses.
"""
from __future__ import annotations

import html as _html
import json
import logging
import uuid
from typing import Any

logger = logging.getLogger(__name__)

# MCP protocol versions this server negotiates (newest first). The
# client asks for one in ``initialize``; we answer with the newest
# version we both support, falling back to our newest when the
# client asks for something unknown.
MCP_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
MCP_PROTOCOL_VERSION = MCP_PROTOCOL_VERSIONS[0]

SERVER_NAME = "sangam"
SERVER_VERSION = "1.0.0"

# JSON-RPC error codes (JSON-RPC 2.0 + MCP conventions).
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602


def agent_allowed_tools(agent: Any) -> list[str]:
    """The agent's saved tool list, filtered to real agent tools.

    Mirrors the ``/agents`` create/update filter (``ALL_TOOLS`` in
    ``agents_routes``): a name that is not a Sangam agent tool can
    never be offered, however it got into the stored JSON.
    """
    from .code_agent import CHAT_AGENT_TOOLS, CODE_AGENT_TOOLS  # noqa: PLC0415 — lazy: keeps this module importable without the loop

    # RAA-F+G judge F1: an external MCP client is never the
    # owner session — computer_* tools are not offered at all.
    allowed_all = {t for t in set(CHAT_AGENT_TOOLS)
                   | set(CODE_AGENT_TOOLS)
                   if not t.startswith("computer_")}
    try:
        names = json.loads(agent.tool_names) if agent.tool_names else []
    except (ValueError, TypeError):
        names = []
    return [t for t in (names or []) if t in allowed_all]


def mcp_tools_for_agent(agent: Any) -> list[dict]:
    """The MCP ``tools/list`` payload for one agent.

    Built from the frozen P3-21 turn contract, not from a live list:
    ``LoopCore.begin_turn`` freezes offered = allowed ∩ registered,
    and the schemas are the contract's frozen copies — so a tool the
    registry does not have is never listed, even when the agent's
    saved list names it.
    """
    from .agent_runtime.loop_core import LoopCore  # noqa: PLC0415 — lazy: same reason as above

    core = LoopCore()
    contract = core.begin_turn(agent_allowed_tools(agent))
    tools = []
    for name in contract.offered:
        schema = contract.tool_schemas.get(name) or {}
        tools.append({
            "name": name,
            "description": schema.get("description") or f"Sangam tool {name}",
            "inputSchema": schema.get("parameters") or {
                "type": "object", "properties": {}},
            # P8-GAP-2 MCP Apps shape: hosts that support apps render
            # the agent's ui:// resource; others ignore _meta.
            "_meta": {"ui": {"resourceUri": app_resource_uri(agent)}},
        })
    return tools


def app_resource_uri(agent: Any) -> str:
    return f"ui://sangam/agent/{getattr(agent, 'id', 'agent')}/app.html"


def app_resource_html(agent: Any) -> str:
    """Self-contained MCP Apps page: lists the agent's tools, no
    external requests, everything escaped."""
    name = _html.escape(str(getattr(agent, "name", "Sangam agent")))
    items = "".join(
        f"<li><strong>{_html.escape(t['name'])}</strong> — "
        f"{_html.escape(t['description'])}</li>"
        for t in mcp_tools_for_agent(agent))
    return ("<!doctype html><html><head><meta charset='utf-8'>"
            f"<title>{name}</title></head><body style='font-family:system-ui;"
            "margin:1rem;line-height:1.5'>"
            f"<h1>{name}</h1><p>Tools this agent offers:</p>"
            f"<ul>{items or '<li>No tools enabled.</li>'}</ul>"
            "</body></html>")


def _error_response(msg_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id,
            "error": {"code": code, "message": message}}


def _result_response(msg_id: Any, result: Any) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


async def _policy_gate(db: Any, agent: Any, user_id: str,
                       tool_name: str,
                       arguments: dict) -> tuple[str | None, bool]:
    """(refusal, needs_approval) for one MCP tools/call (SB-07).

    Same evaluation the agent loop performs, plus two MCP-surface
    laws: a read_only agent never runs a non-read-only tool, and a
    destructive/confirm-tier tool asks per call even when the
    policy (automatic / stored allow_always) would otherwise allow.
    """
    from .agent_runtime.tool_registry import default_registry  # noqa: PLC0415
    from .permission_policy import DEFAULT_POLICY  # noqa: PLC0415

    policy = str(getattr(agent, "approval_policy", None)
                 or "default").strip().lower()
    definition = default_registry.definition(tool_name)
    if policy == "read_only":
        if definition is None or not getattr(definition, "read_only", False):
            return (f"Agent {agent.name!r} is read-only, so MCP tool "
                    f"{tool_name!r} cannot run through it.", False)
        policy = "default"
    stored_choice = None
    if db is not None and user_id:
        try:
            from .permission_policy import load_tool_choice  # noqa: PLC0415

            stored_choice = await load_tool_choice(db, user_id, tool_name)
        except Exception:  # noqa: BLE001 — degrade to matrix default
            stored_choice = None
    decision = DEFAULT_POLICY.evaluate(
        tool_name, arguments, approval_policy=policy,
        stored_choice=stored_choice)
    if decision.decision == "deny":
        return (decision.reason or
                f"Tool {tool_name!r} is denied by policy.", False)
    destructive = definition is not None and (
        getattr(definition, "safety_level", "") == "destructive"
        or getattr(definition, "requires_confirmation", False))
    return None, decision.decision == "ask" or destructive


async def _await_owner_approval(db: Any, user_id: str, tool_name: str,
                                arguments: dict, *, run_id: Any,
                                timeout: float) -> tuple[bool, str]:
    """Wait on the owner's approval gate for one MCP tool call."""
    from .code_agent import (  # noqa: PLC0415 — lazy: loop machinery
        await_approval_gate,
        create_approval_gate,
    )
    from .hooks import record_approval_row, transition_approval_row  # noqa: PLC0415

    approval_id = f"appr-{uuid.uuid4().hex[:12]}"
    gate = create_approval_gate(approval_id, owner_id=user_id)
    if db is not None:
        await record_approval_row(db, approval_id, tool_name, arguments,
                                  run_id=run_id)
    outcome = await await_approval_gate(
        gate, approval_id, db=db, timeout=timeout,
        timeout_reason="Approval timed out (not a refusal)")
    if outcome["timed_out"]:
        return False, (f"Approval needed: {tool_name} was not approved "
                       "in time, so nothing ran. Approve it in Sangam "
                       "and call again.")
    if not outcome["decision"]:
        reason = outcome.get("reason") or "denied by user"
        if db is not None:
            await transition_approval_row(db, approval_id, "denied", reason)
        return False, f"Denied by user: {reason}"
    if db is not None:
        await transition_approval_row(db, approval_id, "approved")
    return True, ""


async def execute_mcp_tool(db: Any, agent: Any, user_id: str,  # noqa: PLR0913,PLR0917 — db + agent + user + tool + args + caller is the call's full identity; a params object would hide it
                           tool_name: str, arguments: dict,
                           client_name: str = "mcp-client",
                           approval_timeout: float = 120.0) -> dict:
    """Run one MCP tool call through the agent-run machinery.

    Returns ``{"ok": True, "result": <tool dict>, "run_id": ...}`` or
    ``{"ok": False, "error": <message>}``. A refused call (tool
    outside the frozen contract, policy deny, read-only agent)
    returns before any run starts — no run record, no journal
    entry, no execution. An ask-tier call waits for the owner's
    approval; denial/timeout executes nothing.
    """
    from .agent_runtime.loop_core import LoopCore  # noqa: PLC0415 — lazy: keeps this module importable without the loop core
    from .agent_runtime.tool_registry import default_registry  # noqa: PLC0415 — lazy: same reason
    from .run_guardrails import (  # noqa: PLC0415 — lazy: same reason
        journal_claim,
        journal_complete,
        journal_key,
    )
    from .run_history import RunOutcome, begin_run, close_run  # noqa: PLC0415 — lazy: same reason

    core = LoopCore()
    core.begin_turn(agent_allowed_tools(agent))
    status, detail = core.check_tool_call(tool_name)
    if status != "ok":
        # The contract's refusal, in the loop's own words — never a
        # substitution, never an execution.
        return {"ok": False, "error": detail or
                f"Tool {tool_name!r} is not offered by this agent."}
    # SB-07 policy gate — evaluate this exact call under the agent's
    # approval policy before anything runs. The MCP client is an
    # external caller; mcp_enabled + the tool list are not a blanket
    # approval for destructive or ask-tier effects.
    refusal, needs_approval = await _policy_gate(
        db, agent, user_id, tool_name, arguments)
    if refusal is not None:
        return {"ok": False, "error": refusal}
    tool_call_id = f"mcp-{uuid.uuid4().hex[:12]}"
    run_id = await begin_run(
        user_id=user_id, kind="agent-mcp",
        title=f"MCP ({client_name}) · {agent.name} · {tool_name}",
        model=getattr(agent, "model_id", None))
    if needs_approval:
        approved, why = await _await_owner_approval(
            db, user_id, tool_name, arguments, run_id=run_id,
            timeout=approval_timeout)
        if not approved:
            await close_run(run_id, user_id, RunOutcome(
                status="error", error=why[:500],
                steps=[{"kind": "tool_call", "content": tool_name,
                        "tool_name": tool_name,
                        "tool_args": dict(arguments)}]))
            return {"ok": False, "error": why, "run_id": run_id}
    # P3-3 journal (exactly-once): claim before executing. A journal
    # failure degrades to unjournaled execution, never to a blocked
    # run — the journal is a safety net, not a gate (same rule as the
    # loop's own journaling in code_agent.run_agent).
    journal_entry_key: str | None = None
    if run_id is not None and db is not None:
        journal_entry_key = journal_key(run_id, tool_call_id)
        try:
            claim = await journal_claim(
                db, key=journal_entry_key, run_id=run_id,
                user_id=user_id, tool=tool_name, args=arguments)
        except Exception:  # noqa: BLE001 — journal never blocks
            logger.warning("MCP tool-call journal claim failed for %s",
                           journal_entry_key, exc_info=True)
            journal_entry_key = None
            claim = {"first": True}
        else:
            # P18-AUTO-AGENT: complete the row actually claimed.
            journal_entry_key = claim.get("key", journal_entry_key)
            if not claim.get("first"):
                if claim.get("status") == "completed" and claim.get("result_json"):
                    try:
                        return {"ok": True,
                                "result": json.loads(claim["result_json"]),
                                "run_id": run_id, "replayed": True}
                    except (ValueError, TypeError, RecursionError):
                        pass
                return {"ok": False,
                        "error": "This tool call was already started and "
                        "its result is unknown (interrupted); refusing to "
                        "re-execute it."}
    try:
        result = await default_registry.execute(tool_name, dict(arguments))
    except Exception as exc:  # noqa: BLE001 — a throwing executor still closes the run
        from .contracts import plain_failure_message  # noqa: PLC0415

        result = {"error": plain_failure_message(
            exc, "That tool could not finish. Try again, or ask "
            "in a different way.")}
    failed = isinstance(result, dict) and bool(result.get("error"))
    if journal_entry_key is not None and db is not None:
        try:
            await journal_complete(
                db, key=journal_entry_key,
                status="failed" if failed else "completed", result=result)
        except Exception:  # noqa: BLE001 — journal never blocks
            logger.warning("MCP tool-call journal complete failed for %s",
                           journal_entry_key, exc_info=True)
    steps = [
        {"kind": "tool_call", "content": tool_name, "tool_name": tool_name,
         "tool_args": dict(arguments)},
        {"kind": "tool_result", "content": json.dumps(result, default=str)[:2000],
         "tool_name": tool_name},
    ]
    await close_run(run_id, user_id, RunOutcome(
        status="error" if failed else "done",
        error=(str(result.get("error"))[:500] if failed else None),
        steps=steps))
    return {"ok": True, "result": result, "run_id": run_id}


async def handle_mcp_message(db: Any, agent: Any, user_id: str,  # noqa: PLR0912,PLR0911 — one dispatch branch per MCP method; splitting would scatter the JSON-RPC error mapping
                             message: dict,
                             client_name: str = "mcp-client") -> dict | None:
    """Dispatch one JSON-RPC 2.0 message for an enabled agent.

    Returns the response object, or None for a notification (no
    ``id`` — nothing is ever sent back for one).
    """
    if not isinstance(message, dict):
        return _error_response(None, INVALID_REQUEST,
                               "MCP message must be a JSON object")
    msg_id = message.get("id")
    is_notification = "id" not in message
    method = message.get("method")
    if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
        if is_notification:
            return None
        return _error_response(msg_id, INVALID_REQUEST,
                               "MCP message must be JSON-RPC 2.0 with a method")
    params = message.get("params") or {}
    if not isinstance(params, dict):
        if is_notification:
            return None
        return _error_response(msg_id, INVALID_PARAMS,
                               "MCP params must be an object")

    if method == "notifications/initialized":
        return None
    if method.startswith("notifications/"):
        return None

    if method == "initialize":
        requested = params.get("protocolVersion")
        negotiated = (requested if requested in MCP_PROTOCOL_VERSIONS
                      else MCP_PROTOCOL_VERSION)
        return _result_response(msg_id, {
            "protocolVersion": negotiated,
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })
    if method == "ping":
        return _result_response(msg_id, {})
    if method == "resources/list":
        return _result_response(msg_id, {"resources": [{
            "uri": app_resource_uri(agent),
            "name": f"{getattr(agent, 'name', 'Agent')} app",
            "mimeType": "text/html;profile=mcp-app"}]})
    if method == "resources/read":
        uri = params.get("uri")
        if uri != app_resource_uri(agent):
            return _error_response(msg_id, INVALID_PARAMS,
                                   "Unknown resource URI")
        return _result_response(msg_id, {"contents": [{
            "uri": uri, "mimeType": "text/html;profile=mcp-app",
            "text": app_resource_html(agent)}]})
    if method == "tools/list":
        return _result_response(msg_id, {"tools": mcp_tools_for_agent(agent)})
    if method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return _error_response(msg_id, INVALID_PARAMS,
                                   "tools/call requires a tool name")
        arguments = params.get("arguments") or {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                return _error_response(msg_id, INVALID_PARAMS,
                                       "tools/call arguments must be a JSON object")
        if not isinstance(arguments, dict):
            return _error_response(msg_id, INVALID_PARAMS,
                                   "tools/call arguments must be a JSON object")
        outcome = await execute_mcp_tool(
            db, agent, user_id, name, arguments, client_name=client_name)
        if not outcome.get("ok"):
            return _error_response(msg_id, INVALID_PARAMS, outcome["error"])
        result = outcome["result"]
        # A tool-level {"error": ...} is a successful MCP call whose
        # content reports the failure (isError), not a JSON-RPC error:
        # the client asked for the tool, the tool ran, the tool failed.
        is_error = isinstance(result, dict) and bool(result.get("error"))
        content_text = json.dumps(result, default=str) if not is_error else str(result.get("error"))
        return _result_response(msg_id, {
            "content": [{"type": "text", "text": content_text}],
            "isError": is_error,
        })
    # Resources/prompts and anything else: not advertised in
    # capabilities, so a conforming client never asks; answer
    # Method not found rather than inventing a surface.
    return _error_response(msg_id, METHOD_NOT_FOUND,
                           f"MCP method not supported: {method}")

