"""api_routes/folder_grants_routes.py — RZ-A shared-folder API.

The owner picks a folder on this computer and shares it with
Sangam's file tools, read-only or read-and-write. This is the
API shape the Settings UI (Lane B) builds on:

  GET    /folder-grants?include_revoked=false
         -> {"grants": [grant, ...], "workspace_root": str}
  POST   /folder-grants {"path": str, "permission": "read"|"write",
                         "label": str (optional)}
         -> 201 {"grant": grant, "undo_journal_id": str|null,
                 "message": str}
            200 with the same shape when the folder was already
            shared (updated/revived, never duplicated)
  PATCH  /folder-grants/{id} {"permission"?, "label"?}
         -> {"grant": grant, "undo_journal_id": str|null}
  DELETE /folder-grants/{id}   (revoke; idempotent)
         -> {"ok": true, "grant": grant,
             "undo_journal_id": str|null}

  grant = {"id", "path", "label", "permission": "read"|"write",
           "exists": bool, "revoked": bool,
           "created_at", "updated_at"}

Errors are plain words: 422 for a path/permission Sangam cannot
accept, 404 for another account's grant, 403 when the caller is
not the signed-in owner session. Managing grants is owner-session
only — a paired phone or a personal API token cannot list,
create, widen or revoke them (refused here and at the auth floor
in effect_kernel/account_security). Every change is written to
the undo journal in the same transaction.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..folder_grants import (
    FolderGrantError,
    common_folder_suggestions,
    create_or_update_grant,
    grant_out,
    list_grants,
    revoke_grant,
    update_grant,
    validate_grant_path,
)
from .common import router


class FolderGrantIn(BaseModel):
    path: str = Field(max_length=4096)
    permission: str = Field(default="read", max_length=8)
    label: str | None = Field(default=None, max_length=120)


class FolderGrantPatchIn(BaseModel):
    permission: str | None = Field(default=None, max_length=8)
    label: str | None = Field(default=None, max_length=120)


def _require_owner_session(request: Request) -> None:
    if getattr(request.state, "auth_kind", None) != "session":
        raise HTTPException(
            status_code=403,
            detail="Shared folders can only be managed from your "
                   "signed-in session on this computer — not from "
                   "a paired phone or an access key.")


@router.get("/folder-grants")
async def list_folder_grants(
    request: Request,
    include_revoked: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    grants = await list_grants(db, current_user.id,
                               include_revoked=include_revoked)
    # RAA-A: honest common-folder starting points (checked on
    # this computer; owner session only, like the grants).
    return {"grants": [grant_out(g) for g in grants],
            "suggestions": common_folder_suggestions(),
            "workspace_root": str(settings.WORKSPACE_ROOT)}


@router.post("/folder-grants/validate")
async def validate_folder_grant(
    payload: FolderGrantIn,
    request: Request,
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    if payload.permission not in ("read", "write"):
        raise HTTPException(status_code=422, detail="Choose read only or read and write.")
    try:
        resolved = validate_grant_path(payload.path)
    except FolderGrantError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    import os
    return {"ok": True, "path": str(resolved), "exists": True,
            "is_dir": True, "writable": os.access(resolved, os.W_OK),
            "warnings": []}


@router.post("/folder-grants")
async def create_folder_grant(
    payload: FolderGrantIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    try:
        grant, created, journal_id = await create_or_update_grant(
            db, current_user.id, path=payload.path,
            permission=payload.permission, label=payload.label)
    except FolderGrantError as exc:
        await db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await db.commit()
    await db.refresh(grant)
    words = ("read and write" if grant.permission == "write"
             else "read")
    return _created_or_ok(created, {
        "created": created,
        "grant": grant_out(grant),
        "undo_journal_id": journal_id,
        "message": f"Sangam can now {words} files in "
                   f"{grant.label or grant.path}.",
    })


def _created_or_ok(created: bool, body: dict):
    return JSONResponse(status_code=201 if created else 200,
                        content=body)


@router.patch("/folder-grants/{grant_id}")
async def patch_folder_grant(
    grant_id: str,
    payload: FolderGrantPatchIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    try:
        result = await update_grant(
            db, current_user.id, grant_id,
            permission=payload.permission, label=payload.label)
    except FolderGrantError as exc:
        await db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="That shared folder could not be found. It "
                   "may have been removed.")
    grant, journal_id = result
    await db.commit()
    await db.refresh(grant)
    return {"grant": grant_out(grant),
            "undo_journal_id": journal_id}


@router.delete("/folder-grants/{grant_id}")
async def delete_folder_grant(
    grant_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    result = await revoke_grant(db, current_user.id, grant_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="That shared folder could not be found. It "
                   "may have been removed.")
    grant, journal_id = result
    await db.commit()
    await db.refresh(grant)
    return {"ok": True, "grant": grant_out(grant),
            "undo_journal_id": journal_id,
            "message": "Sangam can no longer use that folder."}
