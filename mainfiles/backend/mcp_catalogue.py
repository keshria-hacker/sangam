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
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select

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
        "command": ["npx", "-y", "@modelcontextprotocol/server-filesystem@2.5.0", "{folder}"],
        "placeholders": [{"key": "folder", "label": "Folder agents may use", "placeholder": "/home/you/Documents"}],
        "env_keys": [],
    },
    {
        "id": "fetch", "name": "Fetch web pages",
        "description": "Lets agents download a web page you or they name and read it as text.",
        "transport": "stdio",
        "command": ["uvx", "mcp-server-fetch==2026.12.18"],
        "placeholders": [], "env_keys": [],
    },
    {
        "id": "git", "name": "Git repository",
        "description": "Lets agents inspect and commit to one local git repository you choose.",
        "transport": "stdio",
        "command": ["uvx", "mcp-server-git==2026.12.18", "--repository", "{folder}"],
        "placeholders": [{"key": "folder", "label": "Repository folder", "placeholder": "/home/you/project"}],
        "env_keys": [],
    },
    {
        "id": "memory", "name": "Shared memory graph",
        "description": "A small knowledge graph agents can read and update across conversations.",
        "transport": "stdio",
        "command": ["npx", "-y", "@modelcontextprotocol/server-memory@2.2.4"],
        "placeholders": [], "env_keys": [],
    },
    {
        "id": "time", "name": "Time and time zones",
        "description": "Current time and time-zone conversion for agents.",
        "transport": "stdio",
        "command": ["uvx", "mcp-server-time==2026.12.18"],
        "placeholders": [], "env_keys": [],
    },
    {
        "id": "sequential-thinking", "name": "Step-by-step thinking",
        "description": "A scratchpad tool that helps agents break hard problems into steps.",
        "transport": "stdio",
        "command": ["npx", "-y", "@modelcontextprotocol/server-sequential-thinking@2.2.2"],
        "placeholders": [], "env_keys": [],
    },
    {
        "id": "brave-search", "name": "Web search (Brave)",
        "description": "Web search through Brave. Needs your own Brave Search key (API key — a secret code from Brave); searches leave this machine.",
        "transport": "stdio",
        "command": ["npx", "-y", "@modelcontextprotocol/server-brave-search@0.6.2"],
        "placeholders": [], "env_keys": ["BRAVE_API_KEY"],
    },
    {
        "id": "github", "name": "GitHub",
        "description": "Read and write GitHub issues, pull requests and files with your token. The token's permissions are the limit — use a narrowly scoped one.",
        "transport": "stdio",
        "command": ["npx", "-y", "@modelcontextprotocol/server-github@2025.4.8"],
        "placeholders": [], "env_keys": ["GITHUB_PERSONAL_ACCESS_TOKEN"],
    },
)


# P41-PERF: McpServerRow lives in backend.mcp_catalogue_models (light table
# module); re-exported here so importers are unchanged.
from .mcp_catalogue_models import McpServerRow  # noqa: F401,E402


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


# RAD-H: flags that point a download launcher at a custom
# registry/index (or a config file / requirements file that can
# name one). A pinned version fetched from an unapproved source
# is not the approved code, so these are refused outright in the
# launcher-option region (before the command/tool name; after it
# they are the tool's own arguments).
_CUSTOM_SOURCE_FLAGS = frozenset({
    "--registry", "--userconfig", "--globalconfig",
    "--index", "--index-url", "--extra-index-url",
    "--default-index", "--find-links", "--config-file",
    "--with-editable", "--with-requirements",
    # Upgrading past the pin is the same bypass by another name.
    "--upgrade", "--upgrade-package", "-U",
})
# RAE judge: uv's short spellings of --index / --find-links
# (-i=… / -f=…) redirected the pinned download just the same.
# Per-launcher: npx -f is --force, not a source.
_CUSTOM_SOURCE_FLAGS_BY_LAUNCHER = {
    "uvx": frozenset({"-i", "-f"}),
}
# RAE judge: the same redirect by environment value — the
# approval target shows env key names only, never values, so a
# registry/index env value was an unapproved source hiding
# behind a pinned command line.
_CUSTOM_SOURCE_ENV = frozenset({
    "NPM_CONFIG_REGISTRY", "NPM_CONFIG_USERCONFIG",
    "NPM_CONFIG_GLOBALCONFIG",
    "UV_INDEX", "UV_INDEX_URL", "UV_DEFAULT_INDEX",
    "UV_EXTRA_INDEX_URL", "UV_FIND_LINKS", "UV_CONFIG_FILE",
    "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_FIND_LINKS",
})


def _custom_source_env(row: McpServerRow) -> str | None:
    """A registry/index env key on this row, if any (RAE judge)."""
    for key in sorted(env_of(row)):
        if key.upper() in _CUSTOM_SOURCE_ENV:
            return key
    return None
# Launcher options whose separate value is not a package spec
# (``uvx --python 3.12 pkg==1`` must not read 3.12 as the spec).
_VALUE_FLAGS = {
    "npx": frozenset({
        "--shell", "--script-shell", "--node-options", "--prefix",
        "--cache", "--loglevel", "--call", "-c", "--workspace", "-w"}),
    "uvx": frozenset({
        "--python", "-p", "--python-preference", "--python-platform",
        "--index-strategy", "--resolution", "--prerelease",
        "--link-mode", "--keyring-provider", "--cache-dir",
        "--project", "--directory", "--env-file", "--refresh-package",
        "--exclude-newer", "--fork-strategy"}),
}
# Launcher options that carry a download spec as their value.
_SPEC_FLAGS = {
    "npx": frozenset({"-p", "--package"}),
    "uvx": frozenset({"--with", "--from"}),
}


def _download_specs(command: list[str]) -> list[str] | None:
    """Every package spec a download launcher would fetch, or None.

    ``npx``/``uvx`` download code at connect time. RAD-H: judging
    only the first spec let ``npx -p pinned@1 -p evil cmd`` and
    ``uvx --with extra==1 evil`` (main package unpinned) run
    unapproved code under a "pinned" approval, so every spec is
    collected: each ``-p``/``--package`` (npx) and each
    ``--with``/``--from`` (uvx) value, plus the main positional
    spec when no ``-p``/``--from`` names the package. Parsing
    stops at the command/tool name — later arguments belong to
    the tool, not the launcher. Local launchers (python/node
    script) return None — their code is fingerprinted by file
    hash instead. An empty list means a download launcher with
    no spec at all (never approvable).
    """
    if not command or command[0] not in ("npx", "uvx"):
        return None
    launcher = command[0]
    spec_flags = _SPEC_FLAGS[launcher]
    specs: list[str] = []
    named_package = False  # -p (npx) / --from (uvx) named the package
    args = command[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            i += 1
            break
        flag, eq, value = arg.partition("=")
        if flag in spec_flags and (eq or arg in spec_flags):
            if not eq:
                i += 1
                value = args[i] if i < len(args) else ""
            specs.append(value)
            if flag in ("-p", "--package", "--from"):
                named_package = True
        elif flag in _VALUE_FLAGS[launcher] and not eq:
            i += 1  # skip this option's value
        elif arg.startswith("-") and arg != "-":
            pass  # other launcher option; --flag=value carries its value
        else:
            break  # command/tool name or main spec: launcher region ends
        i += 1
    if not named_package and i < len(args):
        # The first positional is the package spec itself.
        specs.append(args[i])
    return specs


def _custom_source_flag(command: list[str]) -> str | None:
    """A custom registry/index flag in the launcher region, if any."""
    if not command or command[0] not in ("npx", "uvx"):
        return None
    spec_flags = _SPEC_FLAGS[command[0]]
    args = command[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            break
        flag, eq, _value = arg.partition("=")
        if flag in _CUSTOM_SOURCE_FLAGS or flag in \
                _CUSTOM_SOURCE_FLAGS_BY_LAUNCHER.get(command[0], ()):
            return flag
        if (flag in spec_flags or flag in _VALUE_FLAGS[command[0]]) \
                and not eq:
            i += 1  # skip the option's value
        elif not arg.startswith("-"):
            break  # command/tool name: the rest is the tool's
        i += 1
    return None


_PINNED_SPEC_RE = re.compile(
    r"^(?:@[\w.-]+/)?[\w.-]+(?:\[[\w.,-]+\])?@\d[\w.+-]*$"  # npm pkg@1.2.3 / uvx pkg[extra]@1.2.3
    r"|^[A-Za-z0-9_.-]+(?:\[[\w.,-]+\])?==\d[\w.+-]*$"      # uvx pkg[extra]==1.2.3
    r"|^(?:git\+)?https?://\S+#[0-9a-f]{40}$")    # git URL at a full commit


def _is_pinned_spec(spec: str) -> bool:
    return bool(_PINNED_SPEC_RE.match(spec or "")) \
        and not spec.endswith(("@latest", "==latest"))


def _code_fingerprints(command: list[str]) -> list[str]:
    """SHA-256 of local code files named in the command (SB-07).

    Approving ``python server.py`` must approve that file's content,
    not whatever the path contains next week. Existing regular
    files among the arguments are hashed; a changed file changes
    the approval target and the server will not reconnect until
    re-approved. Directories (a folder the server may use) are not
    code and are covered by the command line itself.
    """
    from pathlib import Path

    out = []
    for arg in command[1:]:
        try:
            path = Path(arg)
            if path.is_file():
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                out.append(f"code: {arg} sha256:{digest[:16]}")
        except OSError:
            continue
    return out


def approval_target(row: McpServerRow) -> str:
    """The exact string the user approves (SB-07: everything that runs).

    Covers the command line / URL, the environment key names plus a
    fingerprint of their values (values themselves never shown), the
    download spec with its pin, and hashes of local code files.
    Changing any of them changes this string, so the stored
    approval hash no longer matches and the server stays off until
    the owner approves the new target. An empty/corrupt target
    stays empty and can never match an approval.
    """
    if row.transport == "http":
        base = row.url or ""
        if not base:
            return ""
        lines = [base]
    else:
        command = _safe_command(row)
        if not command:
            return ""
        lines = [render_command(command)]
        # RAD-H: every download is named, not just the first —
        # an extra unpinned spec must be visible in what the
        # owner approves (and enabling refuses it regardless).
        specs = _download_specs(command)
        if specs is not None and not specs:
            lines.append("download: (no package named) (UNPINNED)")
        for spec in specs or []:
            lines.append(
                f"download: {spec} "
                f"({'pinned' if _is_pinned_spec(spec) else 'UNPINNED'})")
        source_flag = _custom_source_flag(command)
        if source_flag:
            lines.append(
                f"download source: {source_flag} "
                "(custom source — not allowed)")
        if specs is not None:
            source_env = _custom_source_env(row)
            if source_env:
                lines.append(
                    f"download source: env {source_env} "
                    "(custom source — not allowed)")
        lines.extend(_code_fingerprints(command))
    env = env_of(row)
    if env:
        fingerprint = hashlib.sha256(json.dumps(
            env, sort_keys=True).encode()).hexdigest()[:16]
        lines.append(
            f"env: {', '.join(sorted(env))} (values sha256:{fingerprint})")
    return "\n".join(lines)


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
    # SB-07 download pinning: npx/uvx fetch code at connect time, so
    # an unpinned spec would run whatever is latest that day — code
    # the owner never approved. Exact pins only (pkg@1.2.3,
    # pkg==1.2.3, or a git URL at a full commit hash).
    # RAD-H: every spec must be pinned (extra -p/--with packages
    # included), and a custom registry/index is refused — a pinned
    # version from an unapproved source is not the approved code.
    source_flag = _custom_source_flag(parts)
    if source_flag:
        raise ValueError(
            f"Custom download sources ({source_flag}) are not "
            "allowed: Sangam only downloads a pinned package from "
            "the normal registry, so the code that runs is the "
            "code you approved.")
    specs = _download_specs(parts)
    if specs is not None:
        unpinned = [s for s in specs if not _is_pinned_spec(s)]
        if not specs or unpinned:
            spec = unpinned[0] if unpinned else ""
            raise ValueError(
                f"Pin the exact version to download, like "
                f"{spec or 'package'}@1.2.3 (npx) or "
                f"{spec or 'package'}==1.2.3 (uvx). Every downloaded "
                "package must be pinned; unpinned downloads can "
                "change code without your approval.")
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
                               env=env_of(row) or None, enabled=True,
                               owner_key=row.id)
    command = _safe_command(row)
    if not command:
        raise ValueError(
            f"MCP server {row.name!r} has a damaged command and "
            "cannot start. Edit it and approve it again.")
    return MCPServerConfig(name=row.name, command=[command[0]],
                           args=command[1:], env=env_of(row) or None,
                           enabled=True, owner_key=row.id)


def connected_names() -> set[str]:
    try:
        from .mcp.bridge import _clients  # noqa: PLC0415
        return set(_clients.keys())
    except Exception:  # noqa: BLE001 — status display must not break listing
        return set()


def row_connected(row: McpServerRow) -> bool:
    """RAD-H: this row's own server is connected — a same-named
    server from another account or the env configuration does
    not make this row "connected"."""
    try:
        from .mcp.bridge import _clients, _owners  # noqa: PLC0415
        return row.name in _clients and _owners.get(row.name) == row.id
    except Exception:  # noqa: BLE001 — status display must not break listing
        return False


async def connect_row(db, row: McpServerRow) -> int:
    """Connect one approved+enabled row through the bridge.

    RAD-H: refuses when a same-named server is already connected
    by another account's row or by the env configuration (bridge
    names are global; silently replacing it would hand one
    account's tools to another, and the old DB check missed the
    env server entirely). Ownership is recorded in the bridge
    at connect time, so it is checked there, not guessed from
    rows. Reconnecting this row's own server replaces it."""
    from .mcp.bridge import _clients, _owners, register_mcp_server  # noqa: PLC0415

    if row.name in _clients and _owners.get(row.name) != row.id:
        raise ValueError(
            f"A server named {row.name} is already connected from "
            "another account or the server configuration. Rename "
            "this one to connect it.")
    count = await register_mcp_server(bridge_config(row))
    row.tool_count = count
    row.last_status = "connected"
    row.last_error = ""
    await db.commit()
    return count


async def disconnect_row(db, row: McpServerRow) -> None:
    """Disconnect this row's own server only (RAD-H).

    A same-named server connected by another account or by the
    env configuration stays connected; this row's status is
    still cleared, because for this row it is not running."""
    from .mcp.bridge import unregister_mcp_server  # noqa: PLC0415

    # RAE judge: owner-scoped unregister under the bridge lock —
    # a check here then a force unregister could remove a
    # same-named server that connected in between. Absent name
    # is a harmless no-op in the bridge.
    await unregister_mcp_server(row.name, owner_key=row.id)
    row.last_status = ""
    row.tool_count = 0
    await db.commit()


async def approve_and_enable(db, row: McpServerRow, confirm: str) -> int:
    # SB-07: a legacy row created before pinning (or restored) must
    # not enable with an unpinned download, even with exact confirm.
    # RAD-H: that covers every extra spec and custom sources too.
    if row.transport == "stdio":
        command = _safe_command(row)
        if _custom_source_flag(command):
            raise ValueError(
                "Remove the custom download source first (Sangam "
                "only downloads a pinned package from the normal "
                "registry), then approve.")
        specs = _download_specs(command)
        if specs is not None and _custom_source_env(row):
            raise ValueError(
                "Remove the custom download source from the "
                "environment values first (Sangam only downloads "
                "a pinned package from the normal registry), "
                "then approve.")
        if specs is not None and (
                not specs or not all(map(_is_pinned_spec, specs))):
            raise ValueError(
                "Pin the exact version to download first (edit the "
                "command to pkg@1.2.3 / pkg==1.2.3, every package), "
                "then approve.")
    target = approval_target(row)
    if not target or (confirm or "").strip() != target:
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
