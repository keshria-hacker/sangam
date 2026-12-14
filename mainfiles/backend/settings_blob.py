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


@asynccontextmanager
async def settings_write_lock(user_id: str) -> AsyncIterator[None]:
    lock = _locks.setdefault(str(user_id), asyncio.Lock())
    async with lock:
        yield
