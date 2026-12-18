"""settings_blob.py — P9-STRESS: one corrupt-blob rule for the
per-account settings JSON shared by many surfaces.

Reads degrade to ``{}`` (a corrupt blob must not 500 every surface).
Partial writes are different: a writer that read a corrupt blob as
``{}`` and then saved its one key would silently destroy every other
setting in the blob. So write paths parse with ``for_write=True`` and
fail closed with an honest error, leaving the stored blob untouched
for recovery; the explicit full-replace ``PUT /user/settings`` stays
the deliberate reset path.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

CORRUPT_MESSAGE = (
    "Your saved settings could not be read (the stored settings data "
    "is damaged), so nothing was changed. Saving settings in "
    "Settings → General replaces the damaged data."
)


class SettingsBlobCorrupt(ValueError):
    """Stored settings blob is unparseable / not an object."""


def parse_settings_blob(raw: Any, *, for_write: bool = False) -> dict:
    if not raw:
        return {}
    try:
        values = json.loads(raw)
    except (ValueError, TypeError, RecursionError):  # P12-STRESS: deep nesting
        if for_write:
            raise SettingsBlobCorrupt(CORRUPT_MESSAGE) from None
        return {}
    if not isinstance(values, dict):
        if for_write:
            raise SettingsBlobCorrupt(CORRUPT_MESSAGE)
        return {}
    return values


# Per-user in-process write locks (P9-STRESS): partial writers do
# read-modify-write on the shared blob; two tabs saving different
# keys concurrently must serialise or last-writer-wins loses a key.
# Single-process server, so an asyncio lock per user is the right
# scope; the lock must be taken BEFORE reading the blob.
_locks: dict[str, asyncio.Lock] = {}
_LOCKS_MAX = 512


@asynccontextmanager
async def settings_write_lock(user_id: str) -> AsyncIterator[None]:
    # FIX17-SPEED: bounded — one lock per account id ever seen
    # otherwise accumulated for the process life. Only idle locks
    # (unlocked, no waiters) are forgotten, and the fetch+acquire
    # below has no await between them, so a forgotten lock can
    # never be one a waiter is about to take (the night cap-lock
    # precedent).
    key = str(user_id)
    lock = _locks.get(key)
    if lock is None:
        if len(_locks) >= _LOCKS_MAX:
            for stale in [k for k, held in _locks.items()
                          if not held.locked()
                          and not getattr(held, "_waiters", None)]:
                del _locks[stale]
                if len(_locks) < _LOCKS_MAX:
                    break
        lock = _locks[key] = asyncio.Lock()
    async with lock:
        yield


async def apply_settings_side_effects(blob: dict,
                                      changed_keys: set[str]):
    """Live side effects of a settings save (P47 shared helper).

    Extracted from PUT /user/settings so the agent's set_setting /
    switch_model tools apply exactly what saving in Settings applies:
    the LAN gate/mDNS/marker follow LAN flags at once, and the
    fast-search indexes follow their toggles. Best-effort by design —
    the stored value stands even if a side effect cannot run (the
    route's original contract).
    """
    try:
        from .lan_pairing import (
            bound_host,
            lan_flags_from_blob,
            lan_ipv4_addresses,
            reset_lan_gate_cache,
            sync_lan_marker,
        )
        from .mdns import start_mdns, stop_mdns

        reset_lan_gate_cache()
        lan_on, _require_tls = lan_flags_from_blob(json.dumps(blob))
        # P23-LINK: next normal start binds Wi-Fi iff LAN mode is on.
        sync_lan_marker(lan_on)
        if lan_on and bound_host() == "0.0.0.0":
            start_mdns(8001, enabled=True, ips=lan_ipv4_addresses())
        elif not lan_on:
            stop_mdns()
    except Exception:  # noqa: BLE001 — stored value stands
        pass
    fast_search = None
    if {"filesFastSearch", "emailFastSearch"} & set(changed_keys):
        try:
            from .database import apply_fts_settings

            fast_search = await apply_fts_settings()
        except Exception:  # noqa: BLE001 — stored value stands
            fast_search = None
    return fast_search
