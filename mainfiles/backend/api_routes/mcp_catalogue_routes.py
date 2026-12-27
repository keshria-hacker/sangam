"""api_routes/mcp_catalogue_routes.py — Phase 8 P8-BIG-1.

Library › MCP Servers backend: browse the local curated catalogue,
add a server (disabled), approve the exact command/URL to enable
and connect it live, disable, delete. Owner-scoped throughout —
another account's server is a plain 404. Environment values are
write-only: responses carry key names, never values.
"""
from __future__ import annotations

import json
from typing import Any

from backend.auth import get_current_user
from backend.database import get_db
from backend.mcp_catalogue import (
    CATALOGUE,
    McpServerRow,
    approve_and_enable,
    catalogue_entry,
    row_connected,
    create_server,
    disconnect_row,
    fill_placeholders,
    server_out,
    set_env,
    validate_command,
    validate_env,
    validate_name,
    validate_url,
)
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..preview_tokens import require_session
from .common import router


class AddFromCatalogueIn(BaseModel):
    catalogue_id: str
    name: str = ""
    values: dict[str, Any] = {}
    env: dict[str, str] = {}


class AddCustomIn(BaseModel):
    name: str
    transport: str = "stdio"
    command: list[str] = []
    url: str = ""
    env: dict[str, str] = {}


class UpdateServerIn(BaseModel):
    name: str | None = None
    command: list[str] | None = None
    url: str | None = None
    env: dict[str, str] | None = None


class EnableIn(BaseModel):
    confirm: str


async def _own(db: AsyncSession, user_id: str, server_id: str) -> McpServerRow:
    row = await db.get(McpServerRow, server_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(status_code=404, detail="That connected tool server could not be found.")
    return row


@router.get("/mcp-catalogue")
async def list_catalogue(user=Depends(get_current_user)):
    return {"catalogue": [dict(entry) for entry in CATALOGUE]}


@router.get("/mcp-servers")
async def list_servers(db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    rows = (await db.scalars(select(McpServerRow).where(
        McpServerRow.user_id == user.id).order_by(McpServerRow.created_at))).all()
    # RAD-H: connected means this row's own server, not a
    # same-named one from another account / the env config.
    return {"servers": [server_out(r, connected=row_connected(r)) for r in rows]}


@router.post("/mcp-servers/from-catalogue", status_code=201)
async def add_from_catalogue(payload: AddFromCatalogueIn, request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    require_session(request)  # SB-07 session-only
    entry = catalogue_entry(payload.catalogue_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Not in the catalogue")
    try:
        command = fill_placeholders(list(entry["command"]), payload.values)
        row = await create_server(
            db, user_id=user.id, name=payload.name or entry["id"],
            transport=entry["transport"], command=command,
            env=payload.env, catalogue_id=entry["id"])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return server_out(row, connected=False)


@router.post("/mcp-servers", status_code=201)
async def add_custom(payload: AddCustomIn, request: Request, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    require_session(request)  # SB-07 session-only
    try:
        row = await create_server(
            db, user_id=user.id, name=payload.name,
            transport=payload.transport, command=payload.command,
            url=payload.url, env=payload.env)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return server_out(row, connected=False)


@router.put("/mcp-servers/{server_id}")
async def update_server(server_id: str, payload: UpdateServerIn, request: Request,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    require_session(request)  # SB-07 session-only
    row = await _own(db, user.id, server_id)
    try:
        changed_run_target = False
        if payload.name is not None:
            new_name = validate_name(payload.name)
            if new_name != row.name:
                clash = await db.scalar(select(McpServerRow).where(
                    McpServerRow.user_id == user.id,
                    McpServerRow.name == new_name))
                if clash is not None:
                    raise ValueError(f"You already have a server named {new_name}.")
                if row.enabled:
                    await disconnect_row(db, row)
                row.name = new_name
                changed_run_target = True
        if payload.command is not None and row.transport == "stdio":
            row.command_json = json.dumps(validate_command(payload.command))
            changed_run_target = True
        if payload.url is not None and row.transport == "http":
            row.url = validate_url(payload.url)
            changed_run_target = True
        if payload.env is not None:
            set_env(row, validate_env(payload.env))
            changed_run_target = True
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if changed_run_target and row.enabled:
        # What runs changed: approval no longer covers it. Disable
        # and disconnect until the user approves the new target.
        await disconnect_row(db, row)
        row.enabled = False
        row.approved_hash = ""
    await db.commit()
    await db.refresh(row)
    return server_out(row, connected=row_connected(row))


@router.post("/mcp-servers/{server_id}/enable")
async def enable_server(server_id: str, payload: EnableIn, request: Request,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    require_session(request)  # SB-07 session-only
    row = await _own(db, user.id, server_id)
    try:
        count = await approve_and_enable(db, row, payload.confirm)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — connect failure, reported plainly
        # RY-F: the raw exception text (Errno, paths) was scrubbed
        # centrally into a generic "could not reach a service", so
        # the owner never learned the launcher was missing. Author
        # the plain sentence here; the raw text stays in the
        # owner-scoped server status (last_error).
        if isinstance(exc, FileNotFoundError):
            detail = (
                "Approved, but Sangam could not start that server: "
                "its launcher program was not found on this "
                "computer. Edit the command (for example python3 "
                "instead of python), then enable it again.")
        else:
            detail = (
                "Approved, but connecting to that server failed. "
                "Check its command or address, then enable it "
                "again; the server page shows the last error.")
        raise HTTPException(status_code=502, detail=detail) from exc
    await db.refresh(row)
    out = server_out(row, connected=True)
    out["tool_count"] = count
    return out


@router.post("/mcp-servers/{server_id}/disable")
async def disable_server(server_id: str, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    row = await _own(db, user.id, server_id)
    await disconnect_row(db, row)
    row.enabled = False
    await db.commit()
    await db.refresh(row)
    return server_out(row, connected=False)


@router.delete("/mcp-servers/{server_id}")
async def delete_server(server_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    row = await _own(db, user.id, server_id)
    if row.enabled or row_connected(row):
        await disconnect_row(db, row)
    await db.delete(row)
    await db.commit()
    return {"deleted": True, "id": server_id}
