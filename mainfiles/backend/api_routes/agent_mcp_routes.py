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

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ..agent_mcp import PARSE_ERROR, handle_mcp_message
from ..auth import get_current_user
from ..database import get_db
from .agents_routes import _get_owned

mcp_router = APIRouter()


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
    except ValueError:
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
