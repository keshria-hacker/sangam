"""
api_routes/connectors_routes.py — Phase 5: OAuth connector framework API,
plus the connector programme (SG-0660–SG-0673, D-CONN-1–D-CONN-10).

GET    /connectors — definitions + connected status + configured flag
POST   /connectors — install a custom connector from a manifest (SG-0664/SG-0672)
GET    /connectors/search — search across the caller's connected apps (SG-0670/SG-0673)
GET    /connectors/{name}/authorize — authorize URL (or 422 unconfigured)
GET    /connectors/{name}/callback — exchange code for a token, store encrypted
DELETE /connectors/{name} — disconnect (delete the stored token)
GET    /connectors/{name}/search — search one connected service (SG-0661)
GET    /connectors/{name}/items/{item_id} — read one item (SG-0661)
POST   /connectors/{name}/actions — perform an authorized action (SG-0662)
PUT    /connectors/{name}/permissions — narrow the granted set (SG-0665)
GET    /connectors/{name}/health — connection health (SG-0667)
GET    /connectors/{name}/audit — owner-scoped connector audit rows (SG-0669)

The callback's redirect_uri must match the one used at authorize
time; the frontend passes it as a query param, and the server builds
the same value from the request's own base URL when absent.

Capability routes go through ``connector_service`` — never around it —
so capability gating, permission enforcement, audit, and source
attribution apply identically to the HTTP routes and the unified tool
interface (``connector_<name>_<search|read|action>`` tools).
"""
import asyncio
import json
import logging

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..connector_service import (
    ConnectorError,
    connector_action,
    connector_audit,
    connector_health,
    connector_read,
    connector_search,
    connector_search_all,
    get_mock_backend,
    register_connector_tools,
    unregister_connector_tools,
    update_permissions,
)
from ..connectors import (
    authorize_url,
    get_registry,
    make_state,
    manifest_to_definition,
    register_connector,
    validate_manifest,
    verify_state,
)
from ..connector_backends import has_live_backend as _has_live_backend
from ..contracts import redact_error_message
from ..database import get_db
from ..models import ProviderKey
from .common import router

logger = logging.getLogger(__name__)


class PermissionsIn(BaseModel):
    permissions: list[str]


class ActionIn(BaseModel):
    action: str
    item_id: str


def _connector_out(d, granted: list[str] | None, connected: bool) -> dict:
    return {
        "name": d.name, "label": d.label, "scopes": d.scopes,
        "configured": d.configured,
        "connected": connected,
        "source": d.source,
        "capabilities": list(d.capabilities or []),
        "permissions": list(d.permissions or []),
        "granted_permissions": granted,
        "backend": ("mock" if get_mock_backend(d.name) is not None
                    else "live" if _has_live_backend(d.name) else "none"),
        # RY-G: plain words for the person; the raw server
        # setting names live one click deeper (developer detail).
        "setup_hint": (None if d.configured else
                       f"To connect {d.label}, its client ID and "
                       "secret need to be added first by whoever "
                       "runs this Sangam."),
        "developer_setup_hint": (
            None if d.configured or not d.client_id_env else
            "Server settings (environment variables): "
            f"{d.client_id_env} and {d.client_secret_env}."),
    }


@router.get("/connectors")
async def list_connectors(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    from ..provider_keys import list_provider_key_rows, primary_order

    rows = await list_provider_key_rows(db, user.id)
    # Own oauth rows only: another account's connected service, and a
    # legacy (ownerless) oauth row, are not the caller's connection.
    # FIX34-D: the primary row per connector comes from the rows
    # already loaded (same primary_order get_owned_provider_key_row
    # applies) — re-querying it per connected connector was 1 + N
    # queries for one list load (13 measured at 12 connected).
    own: dict[str, list] = {}
    for r in rows:
        if r.user_id == user.id:
            own.setdefault(r.provider_id, []).append(r)
    connected = set(own)
    out = []
    for d in get_registry().values():
        granted: list[str] | None = None
        if f"oauth:{d.name}" in connected:
            row = primary_order(own[f"oauth:{d.name}"])[0]
            if row is not None:
                try:
                    token = json.loads(row.api_key or "{}")
                except (ValueError, TypeError):
                    token = {}
                granted = token.get("permissions") if isinstance(token, dict) else None
                if not isinstance(granted, list) or not granted:
                    granted = list(d.permissions or [])
        out.append(_connector_out(d, granted, f"oauth:{d.name}" in connected))
    return {"connectors": out}


@router.post("/connectors", status_code=201)
async def install_connector(payload: dict, user=Depends(get_current_user)):
    """Install a custom connector from a manifest (SG-0664/SG-0672).

    The manifest is validated before anything is registered; an invalid
    manifest is refused with every reason named. Nothing is fetched
    from anywhere and no code is loaded — installation is registration.
    """
    try:
        manifest = validate_manifest(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    if manifest.name in get_registry():
        raise HTTPException(status_code=409,
                            detail=f"Connector {manifest.name} is already registered")
    definition = manifest_to_definition(manifest)
    register_connector(definition)
    return {"installed": True, "connector": _connector_out(definition, None, False)}


@router.get("/connectors/search")
async def search_all_connectors(q: str = "", db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    """Search across the caller's connected apps (SG-0670/SG-0673)."""
    return await connector_search_all(db, user.id, q)


@router.get("/connectors/{name}/authorize")
async def connector_authorize(name: str, request: Request, user=Depends(get_current_user)):
    definition = get_registry().get(name)
    if not definition:
        raise HTTPException(status_code=404, detail="Connector not found")
    if not definition.configured:
        raise HTTPException(
            status_code=422,
            # P51B14-B: the customer clicking Connect was told
            # raw environment-variable names; plain next step.
            detail=(f"The {name} connection is not set up on "
                    "this Sangam yet — its client ID and "
                    "secret need to be added first."),
        )
    redirect_uri = str(request.base_url).rstrip("/") + f"/api/connectors/{name}/callback"
    state = make_state(name, user.id)
    return {"authorize_url": authorize_url(definition, redirect_uri, state), "state": state}


@router.get("/connectors/{name}/callback")
async def connector_callback(name: str, code: str, state: str, request: Request,
                             db: AsyncSession = Depends(get_db)):
    """OAuth callback. Authenticated by the signed state token, not by
    a session cookie — the provider redirects here from outside."""
    verified = verify_state(state)
    if not verified:
        raise HTTPException(status_code=403, detail="Invalid or expired state")
    connector_name, user_id = verified
    if connector_name != name:
        raise HTTPException(status_code=403, detail="State does not match connector")
    if not user_id:
        raise HTTPException(status_code=403, detail="Invalid or expired state")
    definition = get_registry().get(name)
    if not definition or not definition.configured:
        raise HTTPException(status_code=422, detail="Connector not configured")
    redirect_uri = str(request.base_url).rstrip("/") + f"/api/connectors/{name}/callback"
    import httpx

    from ..config import http_fetch_timeout
    from ..ingest_url import (
        BodyTooLarge,
        IngestUrlError,
        pinned_request,
        resolve_configured_url_async,
    )

    # FIX10-SEC: the token exchange POSTs the client secret, so
    # it goes through the SSRF-pinned fetcher (https public-only,
    # http loopback-only, no redirects, no re-resolution) with
    # a capped body — a manifest token_url must never aim the
    # secret at a LAN/metadata address or stream unboundedly.
    try:
        target = await resolve_configured_url_async(definition.token_url)
        if name == "notion":
            # Notion: HTTP Basic client auth + JSON body.
            import base64

            basic = base64.b64encode(
                f"{definition.client_id}:{definition.client_secret}"
                .encode()).decode()
            resp = await pinned_request(
                target, "POST", max_bytes=1024 * 1024,
                timeout=http_fetch_timeout(),
                json={"grant_type": "authorization_code", "code": code,
                      "redirect_uri": redirect_uri},
                headers={"Accept": "application/json",
                         "Authorization": f"Basic {basic}",
                         "Notion-Version": "2022-06-28"})
        else:
            data = {
                "client_id": definition.client_id,
                "client_secret": definition.client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            }
            if definition.scopes:
                data["scope"] = " ".join(definition.scopes)
            resp = await pinned_request(
                target, "POST", max_bytes=1024 * 1024,
                timeout=http_fetch_timeout(), data=data,
                headers={"Accept": "application/json"})
    except (httpx.HTTPError, BodyTooLarge, IngestUrlError):
        raise HTTPException(status_code=502, detail="Token exchange failed") from None
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Token exchange failed")
    try:
        token_data = resp.json()
    except ValueError:
        raise HTTPException(
            status_code=502,
            detail="Token exchange returned an unreadable reply") from None
    if not isinstance(token_data, dict):
        raise HTTPException(
            status_code=502,
            detail="Token exchange returned an unreadable reply")
    # Slack nests the user token; everyone else is top-level.
    if name == "slack" and isinstance(token_data.get("authed_user"), dict):
        token_data = {**token_data, **token_data["authed_user"]}
    access = token_data.get("access_token")
    if not isinstance(access, str) or not access:
        raise HTTPException(status_code=502, detail="Token exchange returned no access token")
    try:
        expires_in = int(token_data.get("expires_in") or 0)
    except (TypeError, ValueError):
        expires_in = 0
    stored = json.dumps({
        "access_token": access,
        "refresh_token": token_data.get("refresh_token")
        if isinstance(token_data.get("refresh_token"), str) else None,
        "expires_at": (int(__import__("time").time()) + expires_in)
                      if expires_in > 0 else None,
        "token_type": token_data.get("token_type", "Bearer"),
        # Granted permissions (D-CONN-5): the full declared set at
        # connect time; narrowed only via PUT .../permissions.
        "permissions": list(definition.permissions or []),
    })
    from ..provider_keys import audit_provider_key, get_owned_provider_key_row

    # Per-account (SG-0094 / SG-0147): the token is stored on the row
    # owned by the account named in the verified state token — the
    # user id used to be discarded here, so every OAuth token landed
    # in one global row usable by any account. A legacy row is left in
    # place; re-connecting creates an owned row.
    row = await get_owned_provider_key_row(db, f"oauth:{name}", user_id)
    if row is None:
        row = ProviderKey(provider_id=f"oauth:{name}", user_id=user_id)
        db.add(row)
    row.api_key = stored  # hybrid property encrypts at rest
    audit_provider_key(db, user_id=user_id, action="provider_key.set", provider_id=f"oauth:{name}")
    await db.commit()
    # Unified tool interface (SG-0671, D-CONN-9): the connector's
    # capabilities become tools in the global registry. A failure here
    # must never fail the connect itself — but P4-B1 (P1-5) it must not
    # be silent either: the old ``except Exception: pass`` returned
    # ``connected: true`` while the tools were never registered, so
    # the user believed the connector's tools were available in Chat
    # when they were not. Surface the outcome so the UI can warn.
    try:
        register_connector_tools(name, user_id)
    except Exception as exc:
        logger.exception("connector tools failed to register for %s", name)
        return {"connected": True, "connector": name,
                "tools_registered": False, "tools_error": str(exc)}
    return {"connected": True, "connector": name, "tools_registered": True}


@router.delete("/connectors/{name}")
async def disconnect_connector(name: str, db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    from ..provider_keys import audit_provider_key, delete_provider_key_row, get_owned_provider_key_row

    # Per-account: disconnect deletes only the caller's own row. When
    # the caller has no row, 404 — even if another account is
    # connected, which is not the caller's connection to delete.
    row = await get_owned_provider_key_row(db, f"oauth:{name}", user.id)
    if not row:
        raise HTTPException(status_code=404, detail="Connector not connected")
    db.expunge(row)
    await delete_provider_key_row(db, f"oauth:{name}", user.id)
    audit_provider_key(db, user_id=user.id, action="provider_key.delete", provider_id=f"oauth:{name}")
    await db.commit()
    unregister_connector_tools(name)
    return {"ok": True, "connector": name}


def _translate(exc: ConnectorError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=exc.detail)


@router.get("/connectors/{name}/search")
async def search_connector(name: str, q: str = "", db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    try:
        results = await connector_search(db, user.id, name, q)
    except ConnectorError as exc:
        raise _translate(exc) from exc
    return {"connector": name, "results": results}


@router.get("/connectors/{name}/items/{item_id}")
async def read_connector_item(name: str, item_id: str, db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    try:
        item = await connector_read(db, user.id, name, item_id)
    except ConnectorError as exc:
        raise _translate(exc) from exc
    return {"connector": name, "item": item}


@router.post("/connectors/{name}/actions")
async def perform_connector_action(name: str, payload: ActionIn,
                                   db: AsyncSession = Depends(get_db),
                                   user=Depends(get_current_user)):
    try:
        item = await connector_action(db, user.id, name, payload.action, payload.item_id)
    except ConnectorError as exc:
        raise _translate(exc) from exc
    return {"connector": name, "item": item}


@router.put("/connectors/{name}/permissions")
async def set_connector_permissions(name: str, payload: PermissionsIn,
                                    db: AsyncSession = Depends(get_db),
                                    user=Depends(get_current_user)):
    """Narrow the granted permission set (SG-0665, D-CONN-5)."""
    try:
        granted = await update_permissions(db, user.id, name, list(payload.permissions))
    except ConnectorError as exc:
        raise _translate(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    return {"connector": name, "granted_permissions": granted}


@router.get("/connectors/{name}/health")
async def connector_health_route(name: str, db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    try:
        return await connector_health(db, user.id, name)
    except ConnectorError as exc:
        raise _translate(exc) from exc


@router.get("/connectors/{name}/audit")
async def connector_audit_route(name: str, db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    try:
        rows = await connector_audit(db, user.id, name)
    except ConnectorError as exc:
        raise _translate(exc) from exc
    return {"connector": name, "audit": rows}


class ImportIn(BaseModel):
    item_id: str


@router.post("/connectors/{name}/import", status_code=201)
async def import_connector_item(name: str, payload: ImportIn,
                                db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    """Cloud-picker import (P8-CONN-2): read one connected item and
    save it as the caller's Knowledge file, indexed for chat Q&A.
    Goes through connector_read, so permission/audit rules apply."""
    import re as _re
    import uuid as _uuid

    try:
        item = await connector_read(db, user.id, name, payload.item_id)
    except ConnectorError as exc:
        raise _translate(exc) from exc
    from ..models import UploadedFile

    title = _re.sub(r"[^A-Za-z0-9 _.-]+", "", item["title"]).strip()[:80] or "imported"
    body = item.get("body") or ""
    record = UploadedFile(
        id=_uuid.uuid4().hex[:12], owner_id=user.id,
        filename=f"{title}.txt", stored_path="", extension="txt",
        size_bytes=len(body.encode()), extracted_text=body)
    db.add(record)
    await db.commit()
    chunks = -1
    if body.strip():
        try:
            from ..rag import index_document

            # FIX15-SPEED: embedding/indexing off the event loop.
            chunks = await asyncio.to_thread(
                index_document, record.id, body, record.filename)
        except Exception:  # noqa: BLE001 — file saved; index is best-effort
            chunks = -1
    return {"file_id": record.id, "filename": record.filename,
            "source": name, "chars": len(body), "indexed_chunks": chunks}
