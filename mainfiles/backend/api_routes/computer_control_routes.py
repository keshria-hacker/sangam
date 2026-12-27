"""api_routes/computer_control_routes.py — RAA-F computer control API.

  GET    /computer-control/status    -> state + platform honesty
  PUT    /computer-control/settings  {enabled, approval_mode}
  POST   /computer-control/session   {minutes}  grant session scope
  DELETE /computer-control/session   revoke session scope
  POST   /computer-control/stop      kill switch (off + revoke)
  GET    /computer-control/pending   approvals waiting for owner
  POST   /computer-control/pending/{id}/approve|deny
  GET    /computer-control/activity  audit log (no typed text)
  POST   /computer-control/action    owner's own manual action
                                     {action, ...args} from Settings

Owner session only, every route except the kill switch: a
paired phone may stop computer control (it only removes
authority) but cannot enable, grant, approve, act, or read
the activity; a personal API token can do none of it
(refused here and at the auth floors). The rules live in
backend.computer_control; this module is the thin HTTP shape.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..computer_control import (
    decide_pending,
    grant_session,
    list_activity,
    list_pending,
    perform_action,
    revoke_session,
    set_settings,
    status_for,
    stop_control,
)
from ..database import get_db
from .common import router


class SettingsIn(BaseModel):
    enabled: bool
    approval_mode: str = Field(default="per_action", max_length=16)


class SessionIn(BaseModel):
    minutes: int = Field(default=15, ge=1, le=60)


class ActionIn(BaseModel):
    action: str = Field(max_length=32)
    x: int | None = None
    y: int | None = None
    to_x: int | None = None
    to_y: int | None = None
    button: str = Field(default="left", max_length=8)
    clicks: int = Field(default=1, ge=1, le=2)
    delta: int | None = None
    text: str | None = Field(default=None, max_length=2000)
    keys: list[str] | None = None
    target_label: str | None = Field(default=None, max_length=200)
    app: str | None = Field(default=None, max_length=80)
    window_id: str | None = Field(default=None, max_length=64)


def _require_owner_session(request: Request) -> None:
    if getattr(request.state, "auth_kind", None) != "session":
        raise HTTPException(
            status_code=403,
            detail="Computer control can only be used from your "
                   "signed-in session on this computer — not from "
                   "a paired phone or an access key.")


def _raise_for(result: dict) -> dict:
    if not result.get("ok"):
        raise HTTPException(
            status_code=int(result.get("http_status") or 400),
            detail=result.get("error") or "That did not work.")
    return result


@router.get("/computer-control/status")
async def computer_control_status(
    request: Request,
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    return await status_for(current_user.id)


@router.put("/computer-control/settings")
async def computer_control_settings(
    payload: SettingsIn,
    request: Request,
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    return _raise_for(await set_settings(
        current_user.id, enabled=payload.enabled,
        approval_mode=payload.approval_mode, auth_kind="session"))


@router.post("/computer-control/session")
async def computer_control_grant_session(
    payload: SessionIn,
    request: Request,
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    return _raise_for(await grant_session(
        current_user.id, minutes=payload.minutes,
        auth_kind="session"))


@router.delete("/computer-control/session")
async def computer_control_revoke_session(
    request: Request,
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    return _raise_for(await revoke_session(
        current_user.id, auth_kind="session"))


@router.post("/computer-control/stop")
async def computer_control_stop(
    request: Request,
    current_user=Depends(get_current_user),
):
    # Kill switch exception (judge defer): a paired phone may
    # stop computer control — it only removes authority. A PAT
    # still cannot (auth floors + here).
    if getattr(request.state, "auth_kind", None) not in (
            "session", "paired_device"):
        raise HTTPException(
            status_code=403,
            detail="Computer control can only be stopped from "
                   "your signed-in session or paired phone.")
    return await stop_control(current_user.id, reason="owner stop")


@router.get("/computer-control/pending")
async def computer_control_pending(
    request: Request,
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    return {"pending": await list_pending(current_user.id)}


@router.post("/computer-control/pending/{pending_id}/approve")
async def computer_control_approve(
    pending_id: str,
    request: Request,
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    return _raise_for(await decide_pending(
        current_user.id, pending_id, approve=True,
        auth_kind="session"))


@router.post("/computer-control/pending/{pending_id}/deny")
async def computer_control_deny(
    pending_id: str,
    request: Request,
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    return _raise_for(await decide_pending(
        current_user.id, pending_id, approve=False,
        auth_kind="session"))


@router.get("/computer-control/activity")
async def computer_control_activity(
    request: Request,
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    return {"activity": await list_activity(current_user.id)}


@router.post("/computer-control/action")
async def computer_control_action(
    payload: ActionIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    _require_owner_session(request)
    args = {k: v for k, v in payload.model_dump().items()
            if k != "action" and v is not None}
    result = await perform_action(
        current_user.id, payload.action, args,
        auth_kind="session", owner_direct=True)
    return _raise_for(result)
