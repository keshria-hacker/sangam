"""mcp_catalogue.py — Phase 8 P8-BIG-1: MCP server catalogue.

Before this batch the only way to add an MCP server was editing
``MCP_SERVERS_JSON`` in the server configuration and restarting.
This module is the in-app path, with a deliberately conservative
trust model:

* The catalogue is a **local, curated list shipped in code**. There
  is no remote registry fetch: a third-party list must never decide
  what code runs on the user's machine.
* Adding a server (from the catalogue or custom) creates a
  **disabled** per-user row. Nothing runs.
* Enabling requires an explicit approval that echoes back the exact
  command line / URL that will run. The approved rendering is
  hashed; editing the configuration afterwards disables the server
  again until re-approved.
* Stdio launchers are allowlisted (``npx``, ``uvx``, ``python``,
  ``python3``, ``node``) and executed exec-style, never through a
  shell. HTTP servers must be ``https`` (plain ``http`` only for
  localhost).
* Environment values (API keys etc.) are stored encrypted and are
  never returned by the API — only the key names are shown.
* Enabled servers connect live through ``mcp.bridge`` (no restart)
  and reconnect at startup. Env-configured servers
  (``MCP_SERVERS_JSON``) keep working unchanged and are not
  editable here.

Tables live here on the shared ``Base`` (the ledgers precedent);
``database.init_db`` imports this module and the Alembic revision
mirrors the schema.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import Boolean, LargeBinary, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .security import decrypt_field, encrypt_field

logger = logging.getLogger("sangam.mcp_catalogue")

ALLOWED_LAUNCHERS = ("npx", "uvx", "python", "python3", "node")
MAX_ARGS = 24
MAX_ARG_CHARS = 512
MAX_ENV_KEYS = 16
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
_ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")

# Curated local catalogue. ``command`` may contain ``{folder}`` /
# ``{path}`` placeholders the user fills in when adding; ``env_keys``
# names secrets the server needs (values entered by the user, stored
# encrypted). Descriptions are plain language, including what the
# server can touch — that is the approval-relevant fact.
CATALOGUE: tuple[dict[str, Any], ...] = (
    {
        "id": "filesystem", "name": "Files in a folder",
        "description": "Lets agents read and write files inside one folder you choose — nothing outside it.",
        "transport": "stdio",
        "command": ["npx", "-y", "@modelcontextprotocol/server-filesystem", "{folder}"],
        "placeholders": [{"key": "folder", "label": "Folder agents may use", "placeholder": "/home/you/Documents"}],
        "env_keys": [],
    },
    {
        "id": "fetch", "name": "Fetch web pages",
        "description": "Lets agents download a web page you or they name and read it as text.",
        "transport": "stdio",
        "command": ["uvx", "mcp-server-fetch"],
        "placeholders": [], "env_keys": [],
    },
    {
        "id": "git", "name": "Git repository",
        "description": "Lets agents inspect and commit to one local git repository you choose.",
        "transport": "stdio",
        "command": ["uvx", "mcp-server-git", "--repository", "{folder}"],
        "placeholders": [{"key": "folder", "label": "Repository folder", "placeholder": "/home/you/project"}],
        "env_keys": [],
    },
    {
        "id": "memory", "name": "Shared memory graph",
        "description": "A small knowledge graph agents can read and update across conversations.",
        "transport": "stdio",
        "command": ["npx", "-y", "@modelcontextprotocol/server-memory"],
        "placeholders": [], "env_keys": [],
    },
    {
        "id": "time", "name": "Time and time zones",
        "description": "Current time and time-zone conversion for agents.",
        "transport": "stdio",
        "command": ["uvx", "mcp-server-time"],
        "placeholders": [], "env_keys": [],
    },
    {
        "id": "sequential-thinking", "name": "Step-by-step thinking",
        "description": "A scratchpad tool that helps agents break hard problems into steps.",
        "transport": "stdio",
        "command": ["npx", "-y", "@modelcontextprotocol/server-sequential-thinking"],
        "placeholders": [], "env_keys": [],
    },
    {
        "id": "brave-search", "name": "Web search (Brave)",
        "description": "Web search through Brave. Needs your own Brave Search API key; queries leave this machine.",
        "transport": "stdio",
        "command": ["npx", "-y", "@modelcontextprotocol/server-brave-search"],
        "placeholders": [], "env_keys": ["BRAVE_API_KEY"],
    },
    {
        "id": "github", "name": "GitHub",
        "description": "Read and write GitHub issues, pull requests and files with your token. The token's permissions are the limit — use a narrowly scoped one.",
        "transport": "stdio",
        "command": ["npx", "-y", "@modelcontextprotocol/server-github"],
        "placeholders": [], "env_keys": ["GITHUB_PERSONAL_ACCESS_TOKEN"],
    },
)


class McpServerRow(Base):
    __tablename__ = "mcp_servers"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    name: Mapped[str] = mapped_column(Text)
    catalogue_id: Mapped[str] = mapped_column(Text, default="")
    transport: Mapped[str] = mapped_column(Text, default="stdio")  # stdio|http
    command_json: Mapped[str] = mapped_column(Text, default="[]")
    url: Mapped[str] = mapped_column(Text, default="")
    env_encrypted: Mapped[bytes] = mapped_column(LargeBinary, default=b"")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_hash: Mapped[str] = mapped_column(Text, default="")
    last_status: Mapped[str] = mapped_column(Text, default="")  # connected|error|"" 
    last_error: Mapped[str] = mapped_column(Text, default="")
    tool_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))


def catalogue_entry(catalogue_id: str) -> dict[str, Any] | None:
    return next((e for e in CATALOGUE if e["id"] == catalogue_id), None)


def render_command(command: list[str]) -> str:
    return " ".join(command)


def _safe_command(row: McpServerRow) -> list[str]:
    """Stored command JSON -> list[str]; corrupt degrades to []
    (P9-STRESS: one corrupt row must not break listing/startup, and
    an empty target can never match an approval hash)."""
    try:
        value = json.loads(row.command_json or "[]")
    except (ValueError, TypeError, RecursionError):
        return []
    if not isinstance(value, list) or not all(
            isinstance(p, str) for p in value):
        return []
    return value


def approval_target(row: McpServerRow) -> str:
    """The exact string the user approves: command line or URL."""
    if row.transport == "http":
        return row.url or ""
    return render_command(_safe_command(row))


def _hash_target(target: str) -> str:
    return hashlib.sha256(target.encode()).hexdigest()


def validate_name(name: str) -> str:
    name = (name or "").strip().lower()
    if not _NAME_RE.match(name):
        raise ValueError("Name must be 1–48 characters: lowercase letters, numbers, - or _.")
    return name


def validate_command(command: Any) -> list[str]:
    if not isinstance(command, list) or not command:
        raise ValueError("A command is required for a local (stdio) server.")
    if len(command) > MAX_ARGS:
        raise ValueError(f"Too many command parts (max {MAX_ARGS}).")
    parts = []
    for part in command:
        if not isinstance(part, str) or not part.strip() or len(part) > MAX_ARG_CHARS:
            raise ValueError("Every command part must be short text.")
        if "\x00" in part or "\n" in part:
            raise ValueError("Command parts cannot contain line breaks.")
        parts.append(part.strip())
    launcher = parts[0].rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if launcher not in ALLOWED_LAUNCHERS:
        raise ValueError(
            "Only these launchers are allowed: " + ", ".join(ALLOWED_LAUNCHERS) + ".")
    parts[0] = launcher
    return parts


def validate_url(url: str) -> str:
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ValueError("Enter a full https:// address for the server.")
    if parsed.username or parsed.password:
        raise ValueError("Do not put a password in the address; use an environment value instead.")
    if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Plain http is only allowed for servers on this machine (localhost). Use https.")
    if len(url) > 1024:
        raise ValueError("Address is too long.")
    return url


def validate_env(env: Any) -> dict[str, str]:
    if env is None:
        return {}
    if not isinstance(env, dict) or len(env) > MAX_ENV_KEYS:
        raise ValueError(f"At most {MAX_ENV_KEYS} environment values.")
    out: dict[str, str] = {}
    for key, value in env.items():
        if not isinstance(key, str) or not _ENV_KEY_RE.match(key):
            raise ValueError(f"Environment name {key!r} must look like MY_API_KEY.")
        if not isinstance(value, str) or len(value) > 4096:
            raise ValueError(f"Value for {key} is too long.")
        if value:
            out[key] = value
    return out


def env_keys_of(row: McpServerRow) -> list[str]:
    try:
        raw = decrypt_field(row.env_encrypted or b"")
    except Exception:  # noqa: BLE001 — corrupt env degrades, not 500
        return []
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return sorted(data.keys()) if isinstance(data, dict) else []
    except (ValueError, AttributeError):
        return []


def env_of(row: McpServerRow) -> dict[str, str]:
    try:
        raw = decrypt_field(row.env_encrypted or b"")
    except Exception:  # noqa: BLE001
        return {}
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, str)}
    except (ValueError, AttributeError):
        return {}


def set_env(row: McpServerRow, env: dict[str, str]) -> None:
    row.env_encrypted = encrypt_field(json.dumps(env)) if env else b""


def server_out(row: McpServerRow, *, connected: bool) -> dict[str, Any]:
    target = approval_target(row)
    return {
        "id": row.id, "name": row.name, "catalogue_id": row.catalogue_id,
        "transport": row.transport,
        "command": _safe_command(row) if row.transport == "stdio" else [],
        "url": row.url if row.transport == "http" else "",
        "approval_target": target,
        "env_keys": env_keys_of(row),  # names only — values never leave the server
        "enabled": bool(row.enabled),
        "approved": bool(row.approved_hash) and row.approved_hash == _hash_target(target),
        "connected": connected,
        "tool_count": row.tool_count or 0,
        "last_status": row.last_status or "",
        "last_error": row.last_error or "",
        "source": "catalogue" if row.catalogue_id else "custom",
    }


def fill_placeholders(command: list[str], values: dict[str, Any]) -> list[str]:
    out = []
    for part in command:
        filled = part
        for key in re.findall(r"\{([a-z_]+)\}", part):
            value = str((values or {}).get(key) or "").strip()
            if not value:
                raise ValueError(f"Please fill in: {key}.")
            if len(value) > MAX_ARG_CHARS or "\n" in value or "\x00" in value:
                raise ValueError(f"Value for {key} is not usable.")
            filled = filled.replace("{" + key + "}", value)
        out.append(filled)
    return out


async def create_server(db, *, user_id: str, name: str, transport: str,
                        command: list[str] | None = None, url: str = "",
                        env: dict[str, str] | None = None,
                        catalogue_id: str = "") -> McpServerRow:
    name = validate_name(name)
    existing = await db.scalar(select(McpServerRow).where(
        McpServerRow.user_id == user_id, McpServerRow.name == name))
    if existing is not None:
        raise ValueError(f"You already have a server named {name}.")
    if transport == "stdio":
        command = validate_command(command)
        url = ""
    elif transport == "http":
        url = validate_url(url)
        command = []
    else:
        raise ValueError("Transport must be stdio (local command) or http.")
    row = McpServerRow(
        id=f"mcp-{uuid.uuid4().hex[:12]}", user_id=user_id, name=name,
        catalogue_id=catalogue_id, transport=transport,
        command_json=json.dumps(command or []), url=url, enabled=False)
    set_env(row, validate_env(env))
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


def bridge_config(row: McpServerRow):
    from .mcp.bridge import MCPServerConfig  # noqa: PLC0415 — lazy: bridge pulls tool registry

    if row.transport == "http":
        return MCPServerConfig(name=row.name, url=row.url,
                               env=env_of(row) or None, enabled=True)
    command = _safe_command(row)
    if not command:
        raise ValueError(
            f"MCP server {row.name!r} has a damaged command and "
            "cannot start. Edit it and approve it again.")
    return MCPServerConfig(name=row.name, command=[command[0]],
                           args=command[1:], env=env_of(row) or None,
                           enabled=True)


def connected_names() -> set[str]:
    try:
        from .mcp.bridge import _clients  # noqa: PLC0415
        return set(_clients.keys())
    except Exception:  # noqa: BLE001 — status display must not break listing
        return set()


async def connect_row(db, row: McpServerRow) -> int:
    """Connect one approved+enabled row through the bridge.

    Refuses when another account's server with the same name is
    already connected (bridge names are global; silently replacing
    it would hand one account's tools to another)."""
    from .mcp.bridge import _clients, register_mcp_server  # noqa: PLC0415

    if row.name in _clients:
        other = await db.scalar(select(McpServerRow).where(
            McpServerRow.name == row.name, McpServerRow.enabled.is_(True),
            McpServerRow.id != row.id))
        if other is not None:
            raise ValueError(
                f"A server named {row.name} is already connected from another "
                "account. Rename this one to connect it.")
    count = await register_mcp_server(bridge_config(row))
    row.tool_count = count
    row.last_status = "connected"
    row.last_error = ""
    await db.commit()
    return count


async def disconnect_row(db, row: McpServerRow) -> None:
    from .mcp.bridge import unregister_mcp_server  # noqa: PLC0415

    await unregister_mcp_server(row.name)
    row.last_status = ""
    row.tool_count = 0
    await db.commit()


async def approve_and_enable(db, row: McpServerRow, confirm: str) -> int:
    target = approval_target(row)
    if (confirm or "").strip() != target:
        raise ValueError(
            "Approval must match exactly what will run. Review it and try again.")
    row.approved_hash = _hash_target(target)
    row.enabled = True
    await db.commit()
    try:
        return await connect_row(db, row)
    except Exception as exc:  # noqa: BLE001 — record honestly, stay enabled for retry
        row.last_status = "error"
        row.last_error = str(exc)[:300]
        await db.commit()
        raise


async def reconnect_enabled(db) -> dict[str, int]:
    """Startup: reconnect every enabled+approved row. Never raises."""
    results: dict[str, int] = {}
    try:
        rows = (await db.scalars(select(McpServerRow).where(
            McpServerRow.enabled.is_(True)))).all()
    except Exception:  # noqa: BLE001 — table may not exist on very old DBs pre-migration
        logger.warning("MCP catalogue reconnect skipped", exc_info=True)
        return results
    for row in rows:
        try:
            approved = row.approved_hash == _hash_target(
                approval_target(row)) and bool(approval_target(row))
        except Exception:  # noqa: BLE001 — one corrupt row, not all
            logger.warning("MCP server %s has damaged config; not connecting",
                           getattr(row, "name", "?"), exc_info=True)
            continue
        if not approved:
            logger.warning("MCP server %s enabled but approval stale; not connecting", row.name)
            continue
        try:
            results[row.name] = await connect_row(db, row)
        except Exception as exc:  # noqa: BLE001
            row.last_status = "error"
            row.last_error = str(exc)[:300]
            await db.commit()
            logger.warning("MCP server %s failed to reconnect: %s", row.name, exc)
            results[row.name] = 0
    return results
