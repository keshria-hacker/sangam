"""scheduled_runs.py — Round L: the owner can turn scheduled runs
on inside Sangam, in plain words, instead of a dead end.

Before this, scheduled automations/workflows/triggers/night work
only ran when an environment variable was set before launch
(``SANGAM_RUN_TRIGGERS=1`` / ``SANGAM_WORKFLOW_SCHEDULER=1``). The UI
honestly said "scheduled runs are off in this Sangam, so it will
not run by itself" — but gave the customer no way to turn them on.
A non-technical owner on the desktop app could never use a
schedule at all.

Now the owner switches scheduled runs on (or off) in the UI. The
choice is stored backend-owned in the settings blob
(``scheduled_runs`` internal key, the night/telling precedent):
never writable through the generic settings PUT by a PAT or paired
phone, never settable by the agent's set_setting tool, and
stripped by restore quarantine so a restored backup cannot revive
it. The environment variables still work (a deliberate operator
choice) and are reported honestly as the source.

Safety floors unchanged: this switch alone runs nothing. Every
automation/workflow/trigger is still born off and must be switched
on itself; email/notify/http still never auto-send; delete/
publish/spend/send still need approval (never Always). Scheduled
runs only happen while Sangam is open.
"""
from __future__ import annotations

import json
import os
from typing import Any

SETTINGS_KEY = "scheduled_runs"
_ENV_NAMES = ("SANGAM_RUN_TRIGGERS", "SANGAM_WORKFLOW_SCHEDULER")


def env_enabled() -> bool:
    """Operator opt-in from the launch environment (either name)."""
    return any(os.environ.get(name) == "1" for name in _ENV_NAMES)


def _setting_on(blob: Any) -> bool:
    if not isinstance(blob, dict):
        return False
    stored = blob.get(SETTINGS_KEY)
    # Fail closed on any damaged shape: only an explicit true is on.
    return isinstance(stored, dict) and stored.get("enabled") is True


async def enabled(db: Any) -> bool:
    """Real scheduler truth: env opt-in OR the owner's UI switch.

    The switch is per-account in the blob but scheduled runs are a
    property of this Sangam install (single owner), so any
    account's explicit on counts. Reads degrade to off.
    """
    if env_enabled():
        return True
    try:
        from sqlalchemy import select

        from .models import UserPreference
        from .settings_blob import parse_settings_blob

        rows = (await db.execute(
            select(UserPreference.settings_json))).scalars().all()
        return any(_setting_on(parse_settings_blob(raw)) for raw in rows)
    except Exception:  # noqa: BLE001 — truth read fails closed (off)
        return False


async def state(db: Any, user_id: str) -> dict[str, Any]:
    """Plain state for the UI: on/off, and where the on came from."""
    from .models import UserPreference
    from .settings_blob import parse_settings_blob

    pref = await db.get(UserPreference, user_id)
    mine = _setting_on(parse_settings_blob(
        pref.settings_json if pref else None))
    env = env_enabled()
    on = env or await enabled(db)
    return {
        "enabled": on,
        "switched_on_by_you": mine,
        "on_from_environment": env,
        "message": (
            "Scheduled runs are on. Only automations, workflows and "
            "triggers you switch on will run by themselves, at "
            "their times, while Sangam is open. Sending, spending, "
            "publishing and deleting still ask you first."
            if on else
            "Scheduled runs are off, so nothing runs by itself. "
            "Turn them on here and switched-on automations, "
            "workflows and triggers will run at their times while "
            "Sangam is open. Sending, spending, publishing and "
            "deleting still ask you first."),
    }


async def save(db: Any, user_id: str, value: Any) -> dict[str, Any]:
    """Store the owner's switch. ``value`` must be a real boolean."""
    if not isinstance(value, bool):
        raise ValueError(
            "Scheduled runs must be turned on or off — send true "
            "or false. Nothing was changed.")
    from .models import UserPreference
    from .settings_blob import (
        SettingsBlobCorrupt,
        parse_settings_blob,
        settings_write_lock,
    )

    async with settings_write_lock(user_id):
        pref = await db.get(UserPreference, user_id)
        if pref is None:
            pref = UserPreference(user_id=user_id)
            db.add(pref)
        try:
            blob = parse_settings_blob(pref.settings_json,
                                       for_write=True)
        except SettingsBlobCorrupt as exc:
            raise ValueError(str(exc)) from None
        blob[SETTINGS_KEY] = {"enabled": value}
        pref.settings_json = json.dumps(blob)
        await db.commit()
    return await state(db, user_id)
