"""tools_routes.py — programmatic tools + OpenAPI tool servers (P7-12).

  GET    /tools/programmatic/catalog   tools + approval tiers
  POST   /tools/programmatic/run       sandboxed Python, approved tools
  GET    /tools/openapi/servers        caller's imported servers
  POST   /tools/openapi/servers        import from spec URL or pasted spec
  PATCH  /tools/openapi/servers/{id}   enable/disable, rename, auth update
  DELETE /tools/openapi/servers/{id}
  PATCH  /tools/openapi/servers/{id}/operations/{op}  enable/disable one op
  POST   /tools/openapi/servers/{id}/test   test call (first safe op or given)
  POST   /tools/openapi/servers/{id}/call   call one operation directly

Owner-scoped throughout: another account's server is a plain 404.
Auth secrets are write-only (encrypted, never echoed). Mutations are
session-only for PATs (see account_security blocked patterns).
"""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..jsonutil import loads_or  # P30-PERF: corrupt-blob-safe stored JSON
from ..models import OpenAPIToolServer
from ..openapi_tools import (
    AUTH_TYPES,
    OpenAPIError,
    call_operation,
    fetch_spec,
    parse_spec,
    parse_spec_text,
    sync_server_tools,
    tool_name,
    unregister_server_tools,
    validate_tool_url,
)
from ..preview_tokens import (
    digest_of,
    mint_preview_token,
    redeem_preview_token,
    require_session,
)
from ..programmatic_tools import ProgrammaticError, catalog, run_programmatic
from ..security import EncryptionError, encrypt_field
from .common import router


class ProgrammaticRunIn(BaseModel):
    code: str = Field(max_length=20_000)
    approved_tools: list[str] = Field(default_factory=list, max_length=100)
    confirm_elevated: StrictBool = False
    timeout_seconds: float = Field(default=10.0, ge=1, le=30)


class OpenAPIImportIn(BaseModel):
    spec_url: str = Field(default="", max_length=2000)
    spec_text: str = Field(default="", max_length=2_000_000)
    name: str = Field(default="", max_length=120)
    base_url: str = Field(default="", max_length=2000)
    auth_type: str = Field(default="none", pattern="^(none|bearer|api_key_header|api_key_query|basic)$")
    auth_name: str = Field(default="", max_length=100)
    auth_secret: str = Field(default="", max_length=4000)
    allow_private_host: StrictBool = False
    # SB-07: import only what was previewed, to the host confirmed.
    preview_token: str = Field(default="", max_length=4000)
    confirm_host: str = Field(default="", max_length=500)


class OpenAPIServerPatch(BaseModel):
    enabled: StrictBool | None = None
    name: str | None = Field(default=None, max_length=120)
    auth_type: str | None = Field(
        default=None, pattern="^(none|bearer|api_key_header|api_key_query|basic)$")
    auth_name: str | None = Field(default=None, max_length=100)
    auth_secret: str | None = Field(default=None, max_length=4000)


class OperationPatch(BaseModel):
    enabled: StrictBool


class CallIn(BaseModel):
    operation_id: str = Field(max_length=100)
    arguments: dict[str, Any] = Field(default_factory=dict)


class TestIn(BaseModel):
    operation_id: str = Field(default="", max_length=100)
    arguments: dict[str, Any] = Field(default_factory=dict)


def _operations(server: OpenAPIToolServer) -> list[dict]:
    try:
        ops = json.loads(server.operations_json or "[]")
    except (ValueError, RecursionError):
        return []
    if not isinstance(ops, list):
        return []
    # FIX3-REL: wrong-shape entries (strings, missing keys) 500'd
    # the catalogue; only well-formed operations are listable.
    return [op for op in ops if isinstance(op, dict)
            and op.get("operation_id") and op.get("method")
            and op.get("path")]


def _server_out(server: OpenAPIToolServer) -> dict:
    ops = _operations(server)
    return {
        "id": server.id, "name": server.name,
        "spec_url": server.spec_url, "base_url": server.base_url,
        "auth_type": server.auth_type, "auth_name": server.auth_name,
        "has_auth": bool(server.auth_encrypted),
        "allow_private_host": bool(server.allow_private_host),
        "enabled": bool(server.enabled),
        "operations": [{
            "operation_id": op["operation_id"], "method": op["method"],
            "path": op["path"], "summary": op.get("summary", ""),
            "tier": op.get("tier", "caution"),
            "effect": op.get("effect", "write"),
            "enabled": bool(op.get("enabled", False)),
            "tool_name": tool_name(server.id, op["operation_id"]),
            "parameters_schema": op.get("parameters_schema") or {},
        } for op in ops],
        "last_test": loads_or(server.last_test_json, None)
        if server.last_test_json else None,
        "created_at": server.created_at.isoformat() if server.created_at else None,
    }


async def _owned_server(server_id: str, user_id: str,
                        db: AsyncSession) -> OpenAPIToolServer:
    server = await db.get(OpenAPIToolServer, server_id)
    if server is None or server.user_id != user_id:
        raise HTTPException(status_code=404, detail="Tool server not found")
    return server


async def _sync_owner_servers(user_id: str, db: AsyncSession) -> list[OpenAPIToolServer]:
    rows = (await db.execute(select(OpenAPIToolServer).where(
        OpenAPIToolServer.user_id == user_id))).scalars().all()
    for row in rows:
        sync_server_tools(row)
    return list(rows)


def _encrypt_secret(auth_type: str, secret: str) -> bytes | None:
    if auth_type == "none" or not secret:
        return None
    try:
        return encrypt_field(secret)
    except EncryptionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


# ------------------------------------------------------------ programmatic
@router.get("/tools/programmatic/catalog")
async def programmatic_catalog(db: AsyncSession = Depends(get_db),
                               current_user=Depends(get_current_user)) -> dict:
    servers = await _sync_owner_servers(current_user.id, db)
    own = {tool_name(s.id, op["operation_id"])
           for s in servers for op in _operations(s)}
    return {"tools": catalog(own),
            "limits": {"max_code_chars": 20_000, "max_tool_calls": 50,
                       "max_timeout_seconds": 30}}


@router.post("/tools/programmatic/run")
async def programmatic_run(payload: ProgrammaticRunIn,
                           db: AsyncSession = Depends(get_db),
                           current_user=Depends(get_current_user)) -> dict:
    await _sync_owner_servers(current_user.id, db)
    try:
        return await run_programmatic(
            payload.code, payload.approved_tools,
            confirm_elevated=payload.confirm_elevated,
            owner_id=current_user.id,
            timeout=payload.timeout_seconds)
    except ProgrammaticError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


# ----------------------------------------------------------------- OpenAPI
@router.get("/tools/openapi/servers")
async def list_servers(db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)) -> dict:
    servers = await _sync_owner_servers(current_user.id, db)
    return {"servers": [_server_out(s) for s in servers]}



async def _parse_import(payload: OpenAPIImportIn) -> dict:
    """Fetch/parse + validate an import payload (no writes)."""
    if bool(payload.spec_url.strip()) == bool(payload.spec_text.strip()):
        raise HTTPException(
            status_code=422,
            detail="Provide exactly one of spec_url or spec_text")
    if payload.auth_type not in AUTH_TYPES:
        raise HTTPException(status_code=422, detail="Unknown auth_type")
    try:
        if payload.spec_url.strip():
            spec = await fetch_spec(
                payload.spec_url.strip(),
                allow_private=payload.allow_private_host)
        else:
            spec = parse_spec_text(payload.spec_text)
        parsed = parse_spec(spec, spec_url=payload.spec_url.strip(),
                            base_url_override=payload.base_url.strip())
        # FIX33-D: base-url validation resolves DNS — off-loop.
        await asyncio.to_thread(
            validate_tool_url, parsed["base_url"],
            allow_private=payload.allow_private_host)
    except OpenAPIError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return parsed


def _preview_digest(payload: OpenAPIImportIn, parsed: dict) -> str:
    """Digest binding a preview to exactly what import would create.

    The auth secret itself is never digested into a client-visible
    token; its presence/type/name are, so swapping where the secret
    goes (host, auth shape) invalidates the preview.
    """
    return digest_of({
        "spec_url": payload.spec_url.strip(),
        "base_url": parsed["base_url"],
        "title": parsed["title"],
        "operations": [
            {k: op.get(k) for k in
             ("operation_id", "method", "path", "tier", "effect")}
            for op in parsed["operations"]],
        "auth_type": payload.auth_type,
        "auth_name": payload.auth_name.strip(),
        "has_auth_secret": bool(payload.auth_secret),
        "allow_private_host": payload.allow_private_host,
    })


@router.post("/tools/openapi/preview")
async def preview_server(payload: OpenAPIImportIn, request: Request,
                         current_user=Depends(get_current_user)) -> dict:
    """SB-07 preview: show host + operations + effect tiers, write
    nothing, mint the signed token import must present. The spec is
    untrusted — it can declare a base host different from where it
    was fetched, which is exactly what the owner must see and
    confirm before any auth secret is stored for that host."""
    require_session(request)
    parsed = await _parse_import(payload)
    host = urlparse(parsed["base_url"]).hostname or ""
    spec_host = urlparse(payload.spec_url.strip()).hostname or ""
    return {
        "title": parsed["title"], "version": parsed["version"],
        "base_url": parsed["base_url"], "host": host,
        "spec_host": spec_host,
        "host_differs_from_spec": bool(spec_host and spec_host != host),
        "allow_private_host": payload.allow_private_host,
        "auth_type": payload.auth_type,
        "operations": [{
            "operation_id": op["operation_id"], "method": op["method"],
            "path": op["path"], "summary": op.get("summary", ""),
            "tier": op["tier"], "effect": op["effect"],
            "enabled": False,
        } for op in parsed["operations"]],
        "preview_token": mint_preview_token(
            kind="openapi-import", user_id=current_user.id,
            digest=_preview_digest(payload, parsed)),
    }

@router.post("/tools/openapi/servers", status_code=201)
async def import_server(payload: OpenAPIImportIn, request: Request,
                        db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)) -> dict:
    require_session(request)
    if payload.auth_type != "none" and not payload.auth_secret:
        raise HTTPException(status_code=422,
                            detail="auth_secret is required for this auth_type")
    parsed = await _parse_import(payload)
    # SB-07 host confirmation + signed preview: the owner confirms
    # the exact host calls (and the auth secret) will go to, and the
    # preview token proves this spec/operation set is the one they
    # saw. Either mismatch imports nothing.
    host = urlparse(parsed["base_url"]).hostname or ""
    if payload.confirm_host.strip().lower() != host.lower():
        raise HTTPException(
            status_code=422,
            detail=f"Confirm the host first: calls will go to {host}. "
                   "Preview the import and confirm that exact host.")
    if not redeem_preview_token(
            payload.preview_token, kind="openapi-import",
            user_id=current_user.id,
            digest=_preview_digest(payload, parsed)):
        raise HTTPException(
            status_code=422,
            detail="Preview this import first — the preview expired "
                   "or the spec changed since you saw it.")
    server = OpenAPIToolServer(
        user_id=current_user.id,
        name=(payload.name.strip() or parsed["title"])[:120],
        spec_url=payload.spec_url.strip(),
        base_url=parsed["base_url"],
        auth_type=payload.auth_type,
        auth_name=payload.auth_name.strip(),
        auth_encrypted=_encrypt_secret(payload.auth_type, payload.auth_secret),
        allow_private_host=payload.allow_private_host,
        # SB-07 default-off: server and operations start disabled.
        enabled=False,
        operations_json=json.dumps(parsed["operations"]),
    )
    db.add(server)
    await db.commit()
    await db.refresh(server)
    sync_server_tools(server)
    return _server_out(server)


@router.patch("/tools/openapi/servers/{server_id}")
async def patch_server(server_id: str, payload: OpenAPIServerPatch, request: Request,
                       db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)) -> dict:
    require_session(request)  # SB-07 session-only
    server = await _owned_server(server_id, current_user.id, db)
    if payload.enabled is not None:
        server.enabled = payload.enabled
    if payload.name:
        server.name = payload.name[:120]
    if payload.auth_type is not None:
        server.auth_type = payload.auth_type
        if payload.auth_type == "none":
            server.auth_encrypted = None
    if payload.auth_name is not None:
        server.auth_name = payload.auth_name[:100]
    if payload.auth_secret:
        server.auth_encrypted = _encrypt_secret(
            server.auth_type, payload.auth_secret)
    await db.commit()
    await db.refresh(server)
    sync_server_tools(server)
    return _server_out(server)


@router.delete("/tools/openapi/servers/{server_id}")
async def delete_server(server_id: str, request: Request, db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)) -> dict:
    require_session(request)  # SB-07 session-only
    server = await _owned_server(server_id, current_user.id, db)
    unregister_server_tools(server.id)
    await db.delete(server)
    await db.commit()
    return {"deleted": True, "id": server_id}


@router.patch("/tools/openapi/servers/{server_id}/operations/{operation_id}")
async def patch_operation(server_id: str, operation_id: str, request: Request,
                          payload: OperationPatch,
                          db: AsyncSession = Depends(get_db),
                          current_user=Depends(get_current_user)) -> dict:
    require_session(request)  # SB-07 session-only
    server = await _owned_server(server_id, current_user.id, db)
    ops = _operations(server)
    op = next((o for o in ops if o["operation_id"] == operation_id), None)
    if op is None:
        raise HTTPException(status_code=404, detail="Operation not found")
    op["enabled"] = payload.enabled
    server.operations_json = json.dumps(ops)
    await db.commit()
    await db.refresh(server)
    sync_server_tools(server)
    return _server_out(server)


async def _call(server: OpenAPIToolServer, operation_id: str,
                arguments: dict) -> dict:
    if not server.enabled:
        raise HTTPException(status_code=409, detail="Tool server is disabled")
    op = next((o for o in _operations(server)
               if o["operation_id"] == operation_id), None)
    if op is None:
        raise HTTPException(status_code=404, detail="Operation not found")
    if not op.get("enabled", False):
        raise HTTPException(status_code=409, detail="Operation is disabled")
    return await call_operation(server, op, arguments)


@router.post("/tools/openapi/servers/{server_id}/call")
async def call_server_operation(server_id: str, payload: CallIn, request: Request,
                                db: AsyncSession = Depends(get_db),
                                current_user=Depends(get_current_user)) -> dict:
    require_session(request)  # SB-07 session-only
    server = await _owned_server(server_id, current_user.id, db)
    return await _call(server, payload.operation_id, payload.arguments)


@router.post("/tools/openapi/servers/{server_id}/test")
async def test_server(server_id: str, payload: TestIn, request: Request,
                      db: AsyncSession = Depends(get_db),
                      current_user=Depends(get_current_user)) -> dict:
    require_session(request)  # SB-07 session-only
    server = await _owned_server(server_id, current_user.id, db)
    operation_id = payload.operation_id
    if not operation_id:
        safe = [o for o in _operations(server)
                if o.get("tier") == "safe" and o.get("enabled", False)
                and not any(p.get("required") for p in o.get("params") or [])]
        if not safe:
            raise HTTPException(
                status_code=422,
                detail="No parameter-free safe operation to test with; "
                       "pick an operation and supply arguments")
        operation_id = safe[0]["operation_id"]
    result = await _call(server, operation_id, payload.arguments)
    record = {"operation_id": operation_id,
              "ok": bool(result.get("ok")) and "error" not in result,
              "status": result.get("status"),
              "error": result.get("error"),
              "at": datetime.now(UTC).isoformat()}
    server.last_test_json = json.dumps(record)
    await db.commit()
    return {"test": record, "result": result}
