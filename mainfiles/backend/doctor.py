"""Doctor endpoint module for the agent subsystem (deep-read Wave 1).

ECC's ``doctor.js`` pattern, ported: a self-audit of the harness itself
rather than of the user's code. ``GET /api/system/doctor`` reports one
check per subsystem — providers, keys, skill packs, workspace, MCP
servers, automations — each with a status and, where unhealthy, a fix
hint telling the operator exactly what to do.

MODULE ONLY — this router is intentionally NOT registered in ``api.py``.
The parent wires it in (``app.include_router(doctor_router)`` or the
shared ``/api`` router). Keeping it unregistered here means no other
worker's route table changes, and tests can mount it on a throwaway app.

Privacy: the response contains presence/counts only. It never contains
a key value, a token, or file contents. Mounting note for the parent:
consider putting this router behind the host/admin auth used by the
other ``/system/*`` routes; the module itself takes no auth dependency
so it stays mountable in tests without a user fixture.
"""
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .database import get_db

router = APIRouter()


def _check(name: str, status: str, detail: str = "",
           fix_hint: str | None = None) -> dict[str, Any]:
    check: dict[str, Any] = {"name": name, "status": status, "detail": detail}
    if fix_hint:
        check["fix_hint"] = fix_hint
    return check


def _overall(checks: list[dict[str, Any]]) -> str:
    statuses = [c["status"] for c in checks]
    if "error" in statuses:
        return "error"
    if "warn" in statuses:
        return "warn"
    if "unknown" in statuses:
        return "unknown"
    return "ok"


async def _db_checks(db: Any) -> list[dict[str, Any]]:
    """Provider-key and automation checks. Degrade to unknown, never 500."""
    checks: list[dict[str, Any]] = []
    # P51B12-B: doctor is shown on Home, but these checks
    # still named env vars (DATABASE_URL / WORKSPACE_ROOT /
    # MCP_SERVERS_JSON) and leaked raw exception text. Plain
    # next steps now, like the voice checks batch 10 cleaned.
    if db is None:
        return [
            _check("providers", "unknown", "No database session available.",
                   "Restart Sangam; if this keeps happening, your "
                   "saved data could not be opened."),
            _check("keys", "unknown", "No database session available.",
                   "Restart Sangam; if this keeps happening, your "
                   "saved data could not be opened."),
            _check("automations", "unknown", "No database session available.",
                   "Restart Sangam; if this keeps happening, your "
                   "saved data could not be opened."),
        ]
    try:
        from sqlalchemy import select

        from .models import Automation, ProviderKey
        key_rows = (await db.execute(select(ProviderKey.provider_id))).all()
        key_providers = sorted({row[0] for row in key_rows})
        auto_rows = (await db.execute(
            select(Automation.id, Automation.enabled))).all()
        enabled = sum(1 for row in auto_rows if row[1])
        try:
            from .providers import list_providers_static
            known = list_providers_static()
            configured = [p for p in key_providers if p in known]
            unknown_providers = [p for p in key_providers if p not in known]
        except Exception:  # noqa: BLE001 — static list is best-effort
            known, configured, unknown_providers = {}, key_providers, []
        if not key_providers:
            checks.append(_check(
                "keys", "warn", "No provider key saved yet.",
                "Add a provider key in Settings, Models and providers, "
                "Keys — or use a free local model instead."))
        else:
            # RR-A: provider ids and "(s)" plurals are internal
            # shorthand; name providers as Settings does.
            labels = [str(known[pid].get("label") or pid)
                      if isinstance(known.get(pid), dict) else pid
                      for pid in configured]
            detail = (f"{len(key_providers)} provider "
                      f"key{'s' if len(key_providers) != 1 else ''} saved")
            if labels:
                detail += f" ({', '.join(labels)})"
            if unknown_providers:
                detail += ("; also saved for a provider Sangam no "
                           "longer lists")
            detail += "."
            checks.append(_check("keys", "ok", detail))
        checks.append(_check(
            "providers", "ok" if key_providers else "warn",
            f"{len(configured)} of {len(known)} providers "
            "have a saved key."
            if known else
            f"{len(key_providers)} provider "
            f"key{'s' if len(key_providers) != 1 else ''} saved.",
            None if key_providers else
            "Add a provider key in Settings, Models and providers, Keys."))
        checks.append(_check(
            "automations", "ok",
            f"{len(auto_rows)} "
            f"automation{'s' if len(auto_rows) != 1 else ''}, "
            f"{enabled} switched on."))
    except Exception:  # noqa: BLE001 — doctor never 500s
        checks.extend([
            _check("providers", "unknown",
                   "Your saved providers could not be read.",
                   "Restart Sangam; if this keeps happening, your "
                   "saved data could not be opened."),
            _check("keys", "unknown",
                   "Your saved keys could not be read.",
                   "Restart Sangam; if this keeps happening, your "
                   "saved data could not be opened."),
            _check("automations", "unknown",
                   "Your automations could not be read.",
                   "Restart Sangam; if this keeps happening, your "
                   "saved data could not be opened."),
        ])
    return checks


def _local_checks() -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    # Workspace
    try:
        root = settings.WORKSPACE_ROOT
        exists = root.exists()
        writable = os.access(root, os.W_OK) if exists else False
        if exists and writable:
            checks.append(_check(
                "workspace", "ok",
                "Your workspace folder is ready and Sangam can "
                "write to it."))
        elif exists:
            checks.append(_check(
                "workspace", "error",
                "Sangam cannot write to your workspace folder.",
                "Make this folder writable, then restart Sangam."))
        else:
            checks.append(_check(
                "workspace", "error",
                "Your workspace folder is missing.",
                "Create this folder, then restart Sangam."))
    except Exception:  # noqa: BLE001
        checks.append(_check("workspace", "unknown",
                             "Your workspace folder could not be checked.",
                             "Restart Sangam and try again."))
    # Skill packs
    try:
        from .skills.registry import get_registry
        skills = list(get_registry().skills.values())
        if skills:
            checks.append(_check(
                "packs", "ok",
                f"{len(skills)} skill{'s' if len(skills) != 1 else ''} "
                "ready to use."))
        else:
            checks.append(_check(
                "packs", "warn", "No skills ready yet.",
                "Add skills from the Library if you want them; Sangam "
                "works without them."))
    except Exception:  # noqa: BLE001
        checks.append(_check("packs", "unknown",
                             "Skill packs could not be checked.",
                             "Restart Sangam and try again."))
    # MCP servers (configured, not probed — probing would spawn processes)
    try:
        servers = settings.mcp_server_configs()
        if not servers:
            # RR-A: tool servers are optional — an empty list is a
            # fine setup, not a warning. Same for the voice
            # engines below: alternatives, not requirements.
            checks.append(_check(
                "mcp_servers", "info",
                "No tool servers added. That is fine — add one in "
                "Settings only if you want Sangam to use outside "
                "tools."))
        else:
            names = ", ".join(str(s.get("name", "?")) for s in servers)
            checks.append(_check(
                "mcp_servers", "ok",
                f"{len(servers)} tool server"
                f"{'s' if len(servers) != 1 else ''} added: {names}. "
                "This check does not try to reach them."))
    except Exception:  # noqa: BLE001
        checks.append(_check("mcp_servers", "unknown",
                             "Your tool-server settings could not be read.",
                             "Check them in Settings, then restart Sangam."))
    return checks


# P51B10-B: doctor remediation is shown on Home, but it spoke
# env vars and pip ("Set VOICE_OPENAI_BASE_URL…", "pip install
# faster-whisper") — a desktop customer cannot act on either.
# Plain next step in Voice settings, like the status surfaces
# batches 8/9 cleaned.
_ENGINE_REMEDIATION = {
    "kokoro": "Finish the local speech setup in Voice settings, or "
              "pick another speaking engine there.",
    "faster-whisper": "Finish the local listening setup in Voice "
                      "settings, or pick another listening engine "
                      "there.",
    "openai": "Add your speech server in Voice settings, or leave "
              "it empty to use a local engine.",
    "local-speech": "Add your local speech engine in Voice "
                    "settings and start it, or leave it empty to "
                    "use a built-in engine.",
}


def _engine_checks() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Voice-engine readiness + capability matrix (P3-73 R7+R9):
    generalises the unavailable-with-reason pattern — every missing
    engine is listed with its exact remediation."""
    checks: list[dict[str, Any]] = []
    matrix: list[dict[str, Any]] = []
    try:
        from .voice.engines import describe_engines
        for status in describe_engines():
            remediation = _ENGINE_REMEDIATION.get(
                status.name, "See Voice settings.")
            matrix.append({
                "engine": status.name, "kind": status.kind,
                "available": bool(status.available),
                "reason": status.detail or "",
                "remediation": None if status.available else remediation,
            })
            # RL-B: raw engine-kind shorthand is developer
            # shorthand; a beginner reads speaking/listening.
            kind_plain = {"tts": "Speaking", "stt": "Listening",
                          "tts+stt": "Speaking and listening"}.get(
                              status.kind, "Voice")
            checks.append(_check(
                f"voice:{status.name}",
                "ok" if status.available else "info",
                f"{kind_plain} "
                + ("is ready." if status.available
                   else f"is not ready: {status.detail or 'not set up'}"),
                None if status.available else remediation))
    except Exception:  # noqa: BLE001 — doctor never 500s
        checks.append(_check(
            "voice", "unknown", "Voice engines could not be checked.",
            "Restart Sangam and try again."))
    # Tool registry readiness.
    try:
        from .tools.registry import registry
        enabled = registry.get_enabled()
        checks.append(_check(
            "tools", "ok" if enabled else "warn",
            f"{len(enabled)} "
            f"tool{'s' if len(enabled) != 1 else ''} ready for "
            "Sangam to use.",
            None if enabled else
            "No tools are enabled; check Library > Extensions."))
    except Exception:  # noqa: BLE001
        checks.append(_check(
            "tools", "unknown", "Tools could not be checked.",
            "Restart Sangam and try again."))
    return checks, matrix


@router.get("/system/doctor")
async def system_doctor(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Self-audit of the agent subsystem. Never 500s; unhealthy checks
    carry fix hints. DB-backed checks degrade to 'unknown' when the
    session cannot be read."""
    checks = await _db_checks(db)
    checks.extend(_local_checks())
    engine_checks, matrix = _engine_checks()
    checks.extend(engine_checks)
    missing = [{"name": c["name"], "detail": c["detail"],
                "remediation": c.get("fix_hint")}
               for c in checks if c["status"] in ("warn", "error")]
    return {"status": _overall(checks), "checks": checks,
            "readiness": {"ready": not any(
                              c["status"] == "error" for c in checks),
                          "missing": missing,
                          "engine_matrix": matrix}}
