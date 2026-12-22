"""api_routes/agent_mcp_routes.py — per-agent MCP server endpoint (P3-33).

``POST /mcp/agents/{agent_id}`` — Streamable HTTP, stateless: one
JSON-RPC 2.0 message (or a batch array) per POST, one JSON response
back. A notification-only request answers 202 with an empty body, as
the Streamable HTTP transport requires.

The route lives OUTSIDE ``/api`` on purpose: it is a protocol
endpoint for MCP clients, not part of the REST API surface, so the
``/api`` route table in ARCHITECTURE.md §13.2 and its drift pin are
unaffected by it.

Auth is Sangam's own auth (``get_current_user`` + ``bind_tool_owner``
at mount time, exactly like the ``/api`` router): Bearer <redacted> or
session cookie, no new scheme, no anonymous access. Ownership is
checked first (``_get_owned``: another account's agent id is 404),
then the per-agent ``mcp_enabled`` toggle (disabled is 404 too, so a
disabled agent is indistinguishable from a missing one and never
runs).
"""
from __future__ import annotations

import json

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ..agent_mcp import PARSE_ERROR, handle_mcp_message
from ..auth import get_current_user
from ..database import get_db
from ..agent_access import _get_owned  # Q3-PERF: light helper, agents routes are lazy
from backend.protocol_routers import mcp_router  # noqa: F401 — re-exported; identity pinned (P33-PERF)

# P33-PERF: the router object lives in backend.protocol_routers
# (imported below) so main can mount it before this module
# registers lazily.


def _client_name(request: Request) -> str:
    """Identify the MCP caller for the run record / journal.

    The User-Agent header when a client sends one (Claude Desktop
    sends its own); otherwise the generic label. Truncated — it lands
    in a run title, never in a credential.
    """
    return (request.headers.get("user-agent") or "mcp-client")[:80]


@mcp_router.post("/mcp/agents/{agent_id}")
async def agent_mcp_endpoint(agent_id: str, request: Request,
                             db: AsyncSession = Depends(get_db),
                             current_user=Depends(get_current_user)):
    """Serve one agent as an MCP server (initialize + tools/list/call)."""
    agent = await _get_owned(agent_id, current_user.id, db)
    if not getattr(agent, "mcp_enabled", False):
        raise HTTPException(status_code=404, detail="Agent not found")
    raw = await request.body()
    try:
        payload = json.loads(raw or b"null")
    except (ValueError, RecursionError):  # P16-STRESS: deep nesting
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None,
             "error": {"code": PARSE_ERROR, "message": "Parse error"}},
            status_code=200)
    client_name = _client_name(request)
    if isinstance(payload, list):
        responses = []
        for message in payload:
            resp = await handle_mcp_message(
                db, agent, current_user.id, message, client_name=client_name)
            if resp is not None:
                responses.append(resp)
        if not responses:
            return Response(status_code=202)
        return JSONResponse(responses)
    if not isinstance(payload, dict):
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None,
             "error": {"code": PARSE_ERROR,
                       "message": "MCP request must be a JSON object"}},
            status_code=200)
    response = await handle_mcp_message(
        db, agent, current_user.id, payload, client_name=client_name)
    if response is None:
        # Notification only — Streamable HTTP answers 202, empty.
        return Response(status_code=202)
    return JSONResponse(response)


# ------------------------------------------- P8-MISC-1 MCP analytics server
_ANALYTICS_TOOLS = [
    {"name": "usage_summary",
     "description": "Your model usage analytics for the last N days "
                    "(calls, tokens, cost, latency) — owner-scoped, read-only.",
     "inputSchema": {"type": "object", "properties": {
         "days": {"type": "integer", "minimum": 1, "maximum": 365,
                  "default": 30}}}},
    {"name": "budget_status",
     "description": "Your spend caps and current spend against them.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "telemetry_totals",
     "description": "Provider telemetry totals (opt-in ledger): calls, "
                    "failures, tokens, cost, average latency.",
     "inputSchema": {"type": "object", "properties": {
         "provider": {"type": "string"}}}},
]


async def _analytics_tool(db, user_id: str, name: str, args: dict) -> dict:
    if name == "usage_summary":
        from ..budgets import usage_analytics
        days = args.get("days") or 30
        days = max(1, min(int(days), 365)) if isinstance(days, int) else 30
        return await usage_analytics(db, user_id, days=days)
    if name == "budget_status":
        from ..budgets import load_policy, spend_status
        return {"policy": await load_policy(db, user_id),
                "spend": await spend_status(db, user_id)}
    if name == "telemetry_totals":
        from ..contracts import telemetry_ledger
        provider = args.get("provider")
        return telemetry_ledger.totals(
            provider if isinstance(provider, str) and provider else None)
    raise ValueError(f"Unknown analytics tool {name!r}")


@mcp_router.post("/mcp/analytics")
async def analytics_mcp_endpoint(request: Request,
                                 db: AsyncSession = Depends(get_db),
                                 current_user=Depends(get_current_user)):
    """MCP server over analytics (C22): initialize + tools/list/call,
    read-only, owner-scoped. Same auth as the per-agent MCP server;
    a PAT with read scope can call it, nothing here writes."""
    raw = await request.body()
    try:
        payload = json.loads(raw or b"null")
    except (ValueError, RecursionError):  # P16-STRESS: deep nesting
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None,
             "error": {"code": PARSE_ERROR, "message": "Parse error"}})
    if not isinstance(payload, dict):
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None,
             "error": {"code": PARSE_ERROR,
                       "message": "MCP request must be a JSON object"}})
    msg_id = payload.get("id")
    method = payload.get("method")
    if msg_id is None:
        return Response(status_code=202)
    if method == "initialize":
        result = {"protocolVersion": "2024-11-05",
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "sangam-analytics",
                                 "version": "1.0"}}
    elif method == "tools/list":
        result = {"tools": _ANALYTICS_TOOLS}
    elif method == "tools/call":
        params = payload.get("params") or {}
        name = params.get("name") or ""
        args = params.get("arguments") or {}
        if name not in {t["name"] for t in _ANALYTICS_TOOLS}:
            return JSONResponse({"jsonrpc": "2.0", "id": msg_id, "error": {
                "code": -32602, "message": "That tool could not be "
                "found. Choose one of the listed tools."}})
        try:
            data = await _analytics_tool(db, current_user.id, name, args)
        except Exception as exc:  # noqa: BLE001 — tool error shape
            from ..contracts import plain_failure_message  # noqa: PLC0415

            result = {"content": [{"type": "text",
                                   "text": plain_failure_message(
                                       exc, "That tool could not finish. "
                                       "Try again, or ask in a "
                                       "different way.")}],
                      "isError": True}
        else:
            result = {"content": [{"type": "text",
                                   "text": json.dumps(data, default=str)}],
                      "isError": False}
    elif method == "ping":
        result = {}
    else:
        return JSONResponse({"jsonrpc": "2.0", "id": msg_id, "error": {
            "code": -32601, "message": "That action is not "
            "available here."}})
    return JSONResponse({"jsonrpc": "2.0", "id": msg_id, "result": result})
