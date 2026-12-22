"""
connector_service.py — Connector programme (SG-0660–SG-0673, D-CONN-1–D-CONN-10).

The capability service every connector route and connector tool goes
through. It sits between the HTTP/tool surface and the connector
backends:

* ``_require_connected`` — the caller must hold their OWN ``ProviderKey``
  row ``oauth:<name>`` (a legacy ownerless row never counts as
  connected, mirroring the list/disconnect rules).
* Capability gating — the definition's declared ``capabilities`` decide
  what the connector can serve at all (422 when it cannot).
* Permission gating — the caller's granted permissions (stored per user
  in the token JSON, D-CONN-5) decide what the caller may do (403 when
  they may not, audited, before any backend call).
* Audit — every operation, including denials, writes one owner-scoped
  ``connector.*`` audit row (D-CONN-7).
* Source attribution — every returned item carries ``source`` naming
  the connector that produced it (D-CONN-8/D-CONN-11, SG-0673).

Backends: a ``ConnectorBackend`` is the data plane of one connected
service (search/read/action/ping). Real providers have no backend wired
in this batch — their definitions declare no capabilities, so their
routes answer 422 rather than pretending to work. Mock backends
(``MockConnectorBackend``, in-memory, used by the acceptance harness
and local development) are registered with ``register_mock_backend``.
No backend ever sees a token: the service, not the backend, owns the
connection and permission checks.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from .connectors import (
    CAPABILITY_PERMISSION,
    ConnectorDefinition,
    get_registry,
)
from .connector_backends import BackendError as _LiveBackendError
from .security_guardrails import SecurityAudit, audit_row

AUDIT_RUN_PREFIX = "oauth:"


class ConnectorError(Exception):
    """Base error; ``status`` is the HTTP status the route returns."""

    status = 500

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class ConnectorNotFound(ConnectorError):
    status = 404


class ConnectorNotConnected(ConnectorError):
    status = 404


class ConnectorCapabilityMissing(ConnectorError):
    status = 422


class ConnectorPermissionDenied(ConnectorError):
    status = 403


class ConnectorItemNotFound(ConnectorError):
    status = 404


class ConnectorActionUnknown(ConnectorError):
    status = 422


class ConnectorBackendUnavailable(ConnectorError):
    status = 502


class ConnectorBackendError(Exception):
    """Raised by a backend when the remote service fails."""


# ---------------------------------------------------------------------------
# Items and backends
# ---------------------------------------------------------------------------

@dataclass
class ConnectorItem:
    """One result from a connected service."""

    id: str
    title: str
    body: str = ""
    kind: str = "item"
    archived: bool = False

    def to_dict(self, source: str) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title, "body": self.body,
            "kind": self.kind, "archived": self.archived, "source": source,
        }


class ConnectorBackend:
    """Data plane of one connected service. Subclass per service."""

    def search(self, query: str) -> list[ConnectorItem]:
        raise NotImplementedError

    def read(self, item_id: str) -> ConnectorItem:
        raise NotImplementedError

    def perform_action(self, action: str, item_id: str) -> ConnectorItem:
        raise NotImplementedError

    def ping(self) -> bool:
        raise NotImplementedError


class MockConnectorBackend(ConnectorBackend):
    """In-memory stand-in for a connected service (acceptance harness).

    ``calls`` counts invocations per capability — the enforcement proof
    (a denied permission must leave every counter at zero). ``available``
    simulates an outage: every operation raises and ``ping`` is False.
    """

    ACTIONS = ("archive", "unarchive")

    def __init__(self, items: list[ConnectorItem] | None = None):
        self._items: dict[str, ConnectorItem] = {i.id: i for i in (items or [])}
        self.calls: dict[str, int] = {"search": 0, "read": 0, "action": 0, "ping": 0}
        self.available = True

    def _check_available(self) -> None:
        if not self.available:
            raise ConnectorBackendError("mock backend unavailable")

    def search(self, query: str) -> list[ConnectorItem]:
        self.calls["search"] += 1
        self._check_available()
        needle = query.strip().lower()
        return [i for i in self._items.values()
                if not needle or needle in i.title.lower() or needle in i.body.lower()]

    def read(self, item_id: str) -> ConnectorItem:
        self.calls["read"] += 1
        self._check_available()
        item = self._items.get(item_id)
        if item is None:
            raise KeyError(item_id)
        return item

    def perform_action(self, action: str, item_id: str) -> ConnectorItem:
        self.calls["action"] += 1
        self._check_available()
        if action not in self.ACTIONS:
            raise ValueError(f"unknown action: {action}")
        item = self._items.get(item_id)
        if item is None:
            raise KeyError(item_id)
        item.archived = action == "archive"
        return item

    def ping(self) -> bool:
        self.calls["ping"] += 1
        return self.available


_MOCK_BACKENDS: dict[str, ConnectorBackend] = {}


def register_mock_backend(name: str, backend: ConnectorBackend) -> None:
    """Attach a mock backend to a connector (tests / local development)."""
    _MOCK_BACKENDS[name] = backend


def get_mock_backend(name: str) -> ConnectorBackend | None:
    return _MOCK_BACKENDS.get(name)


def clear_mock_backends() -> None:
    _MOCK_BACKENDS.clear()


# ---------------------------------------------------------------------------
# Connection + permission plumbing
# ---------------------------------------------------------------------------

async def _load_connection(db: Any, user_id: str, name: str):
    """Return (definition, granted permissions, token dict, token row).

    Raises ConnectorNotFound / ConnectorNotConnected. A token row stored
    before permissions existed grants the definition's declared set
    (back-compat, never wider).
    """
    from .provider_keys import get_owned_provider_key_row

    definition = get_registry().get(name)
    if definition is None:
        raise ConnectorNotFound("That connection could not be found. It may have been removed. Nothing was imported.")
    row = await get_owned_provider_key_row(db, f"oauth:{name}", user_id)
    if row is None:
        raise ConnectorNotConnected(f"Connector {name} not connected")
    try:
        token = json.loads(row.api_key or "{}")
    except (ValueError, TypeError):
        token = {}
    if not isinstance(token, dict):
        token = {}
    # P8-CONN-2: refresh an expired access token once, storing the
    # replacement encrypted on the same owned row.
    from .connector_backends import refresh_access_token, token_expired

    if token_expired(token):
        import asyncio

        refreshed = await asyncio.to_thread(
            refresh_access_token, definition, token)
        if refreshed is not None:
            token = refreshed
            row.api_key = json.dumps(token)
            await db.commit()
    granted = token.get("permissions")
    if not isinstance(granted, list) or not granted:
        granted = list(definition.permissions or [])
    return definition, granted, token, row


async def _audit(db: Any, user_id: str, name: str, action: str, summary: str) -> None:
    db.add(audit_row(f"{AUDIT_RUN_PREFIX}{name}", user_id, action, summary))
    await db.commit()


def _require_capability(definition: ConnectorDefinition, capability: str) -> None:
    if capability not in (definition.capabilities or []):
        raise ConnectorCapabilityMissing(
            f"Connector {definition.name} does not support {capability}")


async def _require_permission(db: Any, user_id: str, name: str,
                              granted: list[str], capability: str) -> None:
    needed = CAPABILITY_PERMISSION[capability]
    if needed not in granted:
        await _audit(db, user_id, name, "connector.permission_denied",
                     f"Connector {name}: {capability} denied "
                     f"(missing {needed} permission)")
        raise ConnectorPermissionDenied(
            f"Connector {name}: {capability} requires the {needed} permission")


def _backend_or_unavailable(name: str, token: dict | None = None) -> ConnectorBackend:
    backend = get_mock_backend(name)
    if backend is not None:
        return backend
    # P8-CONN-2: live backend from the caller's own stored token.
    from .connector_backends import make_backend

    live = make_backend(name, str((token or {}).get("access_token") or ""))
    if live is None:
        raise ConnectorBackendUnavailable(
            f"Connector {name} has no backend wired for this connection")
    return live  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Capabilities (SG-0661 search/read, SG-0662 actions)
# ---------------------------------------------------------------------------

async def connector_search(db: Any, user_id: str, name: str,
                           query: str) -> list[dict[str, Any]]:
    definition, granted, token, _row = await _load_connection(db, user_id, name)
    _require_capability(definition, "search")
    await _require_permission(db, user_id, name, granted, "search")
    backend = _backend_or_unavailable(name, token)
    try:
        items = backend.search(query)
    except (ConnectorBackendError, _LiveBackendError) as exc:
        raise ConnectorBackendUnavailable(str(exc)) from exc
    await _audit(db, user_id, name, "connector.search",
                 f"Connector {name}: search {query!r} returned {len(items)} result(s)")
    return [i.to_dict(source=name) for i in items]


async def connector_read(db: Any, user_id: str, name: str,
                         item_id: str) -> dict[str, Any]:
    definition, granted, token, _row = await _load_connection(db, user_id, name)
    _require_capability(definition, "read")
    await _require_permission(db, user_id, name, granted, "read")
    backend = _backend_or_unavailable(name, token)
    try:
        item = backend.read(item_id)
    except KeyError as exc:
        raise ConnectorItemNotFound("That item could not be found there. It may have been removed. Nothing was imported.") from exc
    except (ConnectorBackendError, _LiveBackendError) as exc:
        raise ConnectorBackendUnavailable(str(exc)) from exc
    await _audit(db, user_id, name, "connector.read",
                 f"Connector {name}: read item {item_id}")
    return item.to_dict(source=name)


async def connector_action(db: Any, user_id: str, name: str,
                           action: str, item_id: str) -> dict[str, Any]:
    definition, granted, token, _row = await _load_connection(db, user_id, name)
    _require_capability(definition, "action")
    await _require_permission(db, user_id, name, granted, "action")
    backend = _backend_or_unavailable(name, token)
    try:
        item = backend.perform_action(action, item_id)
    except ValueError as exc:
        raise ConnectorActionUnknown(str(exc)) from exc
    except KeyError as exc:
        raise ConnectorItemNotFound("That item could not be found there. It may have been removed. Nothing was imported.") from exc
    except (ConnectorBackendError, _LiveBackendError) as exc:
        raise ConnectorBackendUnavailable(str(exc)) from exc
    await _audit(db, user_id, name, "connector.action",
                 f"Connector {name}: action {action} on item {item_id}")
    return item.to_dict(source=name)


async def connector_search_all(db: Any, user_id: str,
                               query: str) -> dict[str, Any]:
    """Multi-app search (SG-0670/SG-0673): fan out over the caller's own
    connected connectors that declare search and grant ``read``.

    A connector the caller is not connected to, or whose ``read`` was
    revoked, contributes nothing. One backend failing is recorded in
    ``errors`` and never fails the whole search. Every result names its
    source connector.
    """
    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    searched: list[str] = []
    # FIX34-D: one light query for the caller's own oauth rows up
    # front — _load_connection per registry definition paid a query
    # for every connector ever registered, connected or not, and
    # for connectors that cannot search at all (12 queries measured
    # at 12 registered). Only a connected, search-capable
    # connector still loads its connection (token refresh and the
    # granted-permission check keep their exact semantics).
    from .models import ProviderKey

    connected = set((await db.execute(
        select(ProviderKey.provider_id).where(
            ProviderKey.user_id == user_id,
            ProviderKey.provider_id.like("oauth:%")))).scalars())
    for definition in get_registry().values():
        name = definition.name
        if "search" not in (definition.capabilities or []):
            continue
        if f"oauth:{name}" not in connected:
            continue  # not connected: contributes nothing, silently
        try:
            _def, granted, _token, _row = await _load_connection(db, user_id, name)
        except ConnectorError:
            continue  # not connected: contributes nothing, silently
        if "read" not in granted:
            continue  # read revoked: permission-aware exclusion
        try:
            backend = _backend_or_unavailable(name, _token)
        except ConnectorBackendUnavailable:
            errors.append({"connector": name, "error": "no backend wired"})
            continue
        try:
            items = backend.search(query)
        except (ConnectorBackendError, _LiveBackendError) as exc:
            errors.append({"connector": name, "error": str(exc)})
            continue
        await _audit(db, user_id, name, "connector.search",
                     f"Connector {name}: search {query!r} returned {len(items)} result(s)")
        searched.append(name)
        results.extend(i.to_dict(source=name) for i in items)
    return {"results": results, "connectors": searched, "errors": errors}


# ---------------------------------------------------------------------------
# Permissions (SG-0665), health (SG-0667), audit (SG-0669)
# ---------------------------------------------------------------------------

async def update_permissions(db: Any, user_id: str, name: str,
                             permissions: list[str]) -> list[str]:
    """Narrow (or restore, within the declared set) the granted set.

    Raises ConnectorError (404 when not connected); a set outside the
    definition's declared permissions is a ValueError the route turns
    into a 422 with nothing stored.
    """
    definition, _granted, token, row = await _load_connection(db, user_id, name)
    declared = set(definition.permissions or [])
    outside = sorted(set(permissions) - declared)
    if outside:
        raise ValueError(
            f"permissions outside the connector's declared set: {', '.join(outside)}")
    token["permissions"] = list(permissions)
    row.api_key = json.dumps(token)  # hybrid property re-encrypts at rest
    await _audit(db, user_id, name, "connector.permissions_changed",
                 f"Connector {name}: granted permissions now {', '.join(permissions) or '(none)'}")
    return list(permissions)


def _has_live(name: str) -> bool:
    from .connector_backends import has_live_backend

    return has_live_backend(name)


async def connector_health(db: Any, user_id: str, name: str) -> dict[str, Any]:
    """Connection health (SG-0667). No network probe is ever made to a
    real provider: ``backend_reachable`` is the local mock backend's
    ping when one is registered, else null (not probed)."""
    definition = get_registry().get(name)
    if definition is None:
        raise ConnectorNotFound("That connection could not be found. It may have been removed. Nothing was imported.")
    from .provider_keys import get_owned_provider_key_row

    row = await get_owned_provider_key_row(db, f"oauth:{name}", user_id)
    connected = row is not None
    backend = get_mock_backend(name)
    reachable: bool | None
    if backend is None:
        reachable = None
    else:
        try:
            reachable = bool(backend.ping())
        except Exception:
            reachable = False
    if not connected:
        status = "degraded"
    elif reachable is False:
        status = "unavailable"
    else:
        status = "healthy"
    return {
        "connector": name,
        "status": status,
        "backend": "mock" if backend is not None else (
            "live" if _has_live(name) else "none"),
        "checks": {
            "configured": bool(definition.configured),
            "connected": connected,
            "token_present": connected,
            "backend_reachable": reachable,
        },
    }


async def connector_audit(db: Any, user_id: str, name: str,
                          limit: int = 100) -> list[dict[str, Any]]:
    """Owner-scoped connector audit rows (SG-0669).

    Only the caller's own ``connector.*`` rows for this connector: the
    ``provider_key.*`` rows sharing the same run_id are excluded, and
    another account's rows are never returned.
    """
    if get_registry().get(name) is None:
        raise ConnectorNotFound("That connection could not be found. It may have been removed. Nothing was imported.")
    rows = (await db.execute(
        select(SecurityAudit)
        .where(SecurityAudit.user_id == user_id,
               SecurityAudit.run_id == f"{AUDIT_RUN_PREFIX}{name}",
               SecurityAudit.action.like("connector.%"))
        .order_by(SecurityAudit.created_at.desc())
        .limit(limit)
    )).scalars().all()
    return [{"action": r.action, "summary": r.summary,
             "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in rows]


# ---------------------------------------------------------------------------
# Unified tool interface (SG-0671)
#
# Connector capabilities become ToolDefinitions named
# ``connector_<name>_<search|read|action>`` in the global tool registry —
# the same registry, schema, and ToolExecutor path as builtins and MCP
# tools (``mcp_<server>_<tool>``). The handler closes over a runner
# bound to the caller's session factory; permission failures surface as
# an executor error result through the service's 403 path.
# ---------------------------------------------------------------------------

_REGISTERED_CONNECTOR_TOOLS: dict[str, list[str]] = {}


def connector_tool_definitions(name: str, user_id: str,
                               session_factory: Any) -> list[Any]:
    from .tools.schemas import ToolDefinition

    definition = get_registry().get(name)
    if definition is None:
        raise ConnectorNotFound("That connection could not be found. It may have been removed. Nothing was imported.")

    async def _run(capability: str, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            async with session_factory() as db:
                if capability == "search":
                    items = await connector_search(
                        db, user_id, name, str(arguments.get("query", "")))
                    return {"results": items}
                if capability == "read":
                    return await connector_read(
                        db, user_id, name, str(arguments["item_id"]))
                return await connector_action(
                    db, user_id, name, str(arguments["action"]),
                    str(arguments["item_id"]))
        except ConnectorError as exc:
            return {"error": exc.detail}
        except Exception as exc:  # noqa: BLE001 — tool errors are data
            return {"error": str(exc)}

    tools: list[Any] = []
    for capability in (definition.capabilities or []):
        if capability == "search":
            async def _search(**arguments: Any) -> Any:
                return await _run("search", arguments)

            tools.append(ToolDefinition(
                name=f"connector_{name}_search",
                description=f"Search {definition.label} (connector {name})",
                parameters={"type": "object",
                            "properties": {"query": {"type": "string"}},
                            "required": ["query"]},
                handler=_search, capabilities=["connector"],
                safety_level="safe", read_only=True, category="general"))
        elif capability == "read":
            async def _read(**arguments: Any) -> Any:
                return await _run("read", arguments)

            tools.append(ToolDefinition(
                name=f"connector_{name}_read",
                description=f"Read an item from {definition.label} (connector {name})",
                parameters={"type": "object",
                            "properties": {"item_id": {"type": "string"}},
                            "required": ["item_id"]},
                handler=_read, capabilities=["connector"],
                safety_level="safe", read_only=True, category="general"))
        elif capability == "action":
            async def _action(**arguments: Any) -> Any:
                return await _run("action", arguments)

            tools.append(ToolDefinition(
                name=f"connector_{name}_action",
                description=f"Perform an authorized action in {definition.label} (connector {name})",
                parameters={"type": "object",
                            "properties": {"action": {"type": "string"},
                                           "item_id": {"type": "string"}},
                            "required": ["action", "item_id"]},
                handler=_action, capabilities=["connector"],
                safety_level="caution", read_only=False, category="general"))
    return tools


def register_connector_tools(name: str, user_id: str,
                             session_factory: Any = None) -> list[str]:
    """Register a connector's tools in the global registry (on connect)."""
    from .database import AsyncSessionLocal
    from .tools.registry import registry

    unregister_connector_tools(name)
    factory = session_factory or AsyncSessionLocal
    names: list[str] = []
    for tool in connector_tool_definitions(name, user_id, factory):
        registry.register(tool)
        names.append(tool.name)
    _REGISTERED_CONNECTOR_TOOLS[name] = names
    return names


def unregister_connector_tools(name: str) -> list[str]:
    """Remove a connector's tools from the global registry (on disconnect)."""
    from .tools.registry import registry

    names = _REGISTERED_CONNECTOR_TOOLS.pop(name, [])
    for tool_name in names:
        registry.unregister(tool_name)
    return names
