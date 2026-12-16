"""
api_routes/settings_routes.py — typed user settings (Phase 2 studio shell).

Generic key-value settings backed by user_preferences.settings_json.
The frontend's settings_schema.js is the source of truth for keys/defaults.

Upgrade path (SG-0171, 2026-12-05): stored blobs are versioned by the
``settingsVersion`` key inside the blob (absent = version 0, written
before versioning existed). GET migrates a legacy blob on read via
``backend.schema_migration.migrate_settings`` and persists the migrated
form — a one-time upgrade write derived from the user's own values.
PUT validates every known key against the schema and rejects invalid
config with 422 (nothing stored); unknown keys are dropped as migration
and reported, so old clients sending retired keys are not bricked.
A blob whose version is newer than this build, or whose version marker
is not an integer, cannot be migrated: GET serves schema defaults and
leaves the stored blob untouched rather than guessing or destroying it.
"""
import json

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..conditional_json import conditional_json
from ..database import get_db
from ..models import UserPreference
from ..schema_migration import (
    INTERNAL_SETTINGS_KEYS,
    migrate_settings,
    validate_settings,
)
from .common import router


class SettingsIn(BaseModel):
    settings: dict


@router.get("/user/settings")
async def get_user_settings(db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user),
                            request: Request = None):
    """Return the user's settings blob, migrated to the current version.

    An empty dict when unset; a corrupt (non-JSON) blob also returns an
    empty dict, as before — it is unrecoverable, not migrated. The
    response carries the additive ``migrated`` flag and ``migration``
    report; the frontend reads only ``settings``.
    """
    pref = await db.get(UserPreference, user.id)
    if not pref or not pref.settings_json:
        return conditional_json(request, {"settings": {}, "migrated": False,
                                     "migration": None})
    try:
        stored = json.loads(pref.settings_json)
    except (ValueError, TypeError, RecursionError):
        return conditional_json(request, {"settings": {}, "migrated": False,
                                     "migration": None})
    if not isinstance(stored, dict):
        return conditional_json(request, {"settings": {}, "migrated": False,
                                     "migration": None})
    try:
        migrated, report = migrate_settings(stored)
    except ValueError as exc:
        # Unmigratable (e.g. a future version): serve defaults and leave
        # the stored blob untouched — never guess, never destroy.
        return {"settings": {}, "migrated": False,
                "migration": {"error": str(exc)}}
    if report["changed"]:
        # P32-PERF/STRESS: this GET is a writer (one-time migration),
        # so it takes the same per-user write lock as PUT and every
        # partial writer, and re-reads inside it. Without this, a
        # concurrent PUT landing between the read above and the
        # commit below was silently overwritten by the stale
        # migrated blob (lost update). The common path (blob already
        # current) stays lock-free.
        from backend.settings_blob import settings_write_lock

        async with settings_write_lock(user.id):
            await db.refresh(pref)
            try:
                fresh = json.loads(pref.settings_json or "{}")
            except (ValueError, TypeError, RecursionError):
                fresh = None
            if isinstance(fresh, dict):
                try:
                    migrated, report = migrate_settings(fresh)
                except ValueError as exc:
                    return conditional_json(
                    request, {"settings": {}, "migrated": False,
                              "migration": {"error": str(exc)}})
                if report["changed"]:
                    pref.settings_json = json.dumps(migrated)
                    await db.commit()
    # P40-PERF: the 30 s settings sync poll revalidates by ETag —
    # an unchanged blob answers 304 instead of the whole settings
    # body on the phone's LAN link.
    return conditional_json(
        request, {"settings": migrated, "migrated": report["changed"],
                  "migration": report})


@router.put("/user/settings")
async def put_user_settings(payload: SettingsIn, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    from backend.settings_blob import settings_write_lock

    async with settings_write_lock(user.id):
        """Replace the user's settings blob (validated server-side).

        Known keys with invalid values (wrong type, out-of-range number,
        unknown select option, bad multiselect) are rejected with 422 and
        nothing is stored. Unknown keys are dropped as migration and
        reported; the stored blob is always stamped with the current
        settings version.
        """
        if not isinstance(payload.settings, dict):
            raise HTTPException(status_code=422, detail="settings must be an object")
        # Cap size to avoid abuse
        blob = json.dumps(payload.settings)
        if len(blob) > 100_000:
            raise HTTPException(status_code=422, detail="settings too large")
        errors = validate_settings(payload.settings)
        if errors:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid settings for: {', '.join(errors)}",
            )
        pref = await db.get(UserPreference, user.id)
        # P9-STRESS: the frontend sends schema keys only; backend-owned
        # internal keys already stored must survive a settings save.
        merged = dict(payload.settings)
        if pref is not None and pref.settings_json:
            try:
                stored = json.loads(pref.settings_json)
            except (ValueError, TypeError, RecursionError):
                stored = {}
            if isinstance(stored, dict):
                for key in INTERNAL_SETTINGS_KEYS:
                    if key in stored and key not in merged:
                        merged[key] = stored[key]
        migrated, report = migrate_settings(merged)
        if pref is None:
            pref = UserPreference(user_id=user.id)
            db.add(pref)
        pref.settings_json = json.dumps(migrated)
        await db.commit()
        # P7-2b: LAN toggle takes effect immediately — drop the LanGate
        # cache and start/stop mDNS (advertising only when bound to LAN).
        try:
            from ..lan_pairing import bound_host, lan_flags_from_blob, lan_ipv4_addresses, reset_lan_gate_cache, sync_lan_marker
            from ..mdns import start_mdns, stop_mdns

            reset_lan_gate_cache()
            lan_on, _require_tls = lan_flags_from_blob(pref.settings_json)
            # P23-LINK: next normal start binds Wi-Fi iff LAN mode is on.
            sync_lan_marker(lan_on)
            if lan_on and bound_host() == "0.0.0.0":
                start_mdns(8001, enabled=True, ips=lan_ipv4_addresses())
            elif not lan_on:
                stop_mdns()
        except Exception:
            pass
        # P16-LEFTOVERS: faster file/email search toggles take effect
        # on save — build/drop the derived index now and report the
        # honest state (env override wins over the toggle). Only when
        # the save actually carries a toggle, so unrelated settings
        # saves never pay an index check.
        fast_search = None
        if {"filesFastSearch", "emailFastSearch"} & set(payload.settings):
            try:
                from ..database import apply_fts_settings

                fast_search = await apply_fts_settings()
            except Exception:
                fast_search = None
        return {"ok": True, "migrated": report["changed"],
                "migration": report, "fast_search": fast_search}
