"""Runtime feature-flag overrides.

Flags default from env (settings.FEATURE_*) but can be toggled at runtime via
POST /api/features/{name}. Overrides persist in ``{mainfiles}/feature_flags.json``
(redirectable via ``SANGAM_FEATURE_FLAGS_PATH`` — QA-06: tests must never
read or write the live overrides file next to the code)
and take precedence over env defaults. Use :func:`is_enabled` as the single
source of truth instead of reading ``settings.FEATURE_*`` directly.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

from .config import settings
from .json_store import atomic_update

log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parents[1]
OVERRIDES_PATH = Path(
    os.environ.get("SANGAM_FEATURE_FLAGS_PATH")
    or BASE_DIR / "feature_flags.json"
)

#: Canonical flag names (without the FEATURE_ prefix, lowercase).
KNOWN_FLAGS = (
    "voice",
    "image_gen",
    "multi_agent",
    "learning",
    "analytics",
    "spec_kit",
    "mcp",
    "reasoning_effort",
    "web_search",
    "response_quality",
)

_lock = threading.RLock()


class _Cache:
    """One mutable holder for the cached map, so no function needs a
    ``global`` statement to refresh it (PLW0603)."""

    overrides: dict[str, bool] | None = None
    # (mtime_ns, size) of the file the cached map was read from, and which
    # path it was read from — D-FIN8-2: the cache must notice when another
    # process rewrites the file, or it serves stale flags forever.
    stat: tuple[int, int] | None = None
    path: str | None = None


_cache = _Cache()


def _stat(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    else:
        return (st.st_mtime_ns, st.st_size)


def _read_with_stat(path: Path) -> tuple[dict[str, bool], tuple[int, int] | None]:
    """Read the overrides file, returning the map and the stat it came from.

    Stat-read-stat: if the file changes while it is being read, re-read
    (bounded), so the returned stat always describes the returned content
    — otherwise a concurrent writer could leave the cache claiming a
    fresh stat for stale content.
    """
    for _ in range(3):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            parsed = {str(k): bool(v) for k, v in data.items()} if isinstance(data, dict) else {}
        except FileNotFoundError:
            # No overrides file yet (first run): empty map, not an error.
            parsed = {}
        except Exception as exc:  # noqa: BLE001
            log.warning("Could not load feature flag overrides: %s", exc)
            parsed = {}
        stat = _stat(path)
        if _stat(path) == stat:
            return parsed, stat
    return parsed, _stat(path)


def _load() -> dict[str, bool]:
    """Return the current runtime overrides (flag name -> enabled).

    D-FIN8-2: the map used to be cached in-process forever, so a second
    server process never saw another process's toggles (and two processes
    setting different flags lost one — the same lost-update class OPT-9
    closed for the hook queue / phone tokens / breaker state). The cache
    is now validated against the file's stat on every call (one ``stat``
    per call; the file itself is re-read only when it changed).
    """
    with _lock:
        path = Path(OVERRIDES_PATH)
        if (
            _cache.overrides is None
            or _cache.path != str(path)
            or _stat(path) != _cache.stat
        ):
            _cache.overrides, _cache.stat = _read_with_stat(path)
            _cache.path = str(path)
        return dict(_cache.overrides)


def get_overrides() -> dict[str, bool]:
    """Return the current runtime overrides (flag name -> enabled)."""
    return _load()


def set_override(name: str, enabled: bool) -> dict[str, bool]:
    """Persist a runtime override and return the full override map.

    D-FIN8-2: this used to load the (possibly stale) in-memory map and
    persist it with a plain ``write_text`` — two processes toggling
    different flags lost one (repro: 3/3 runs lose ``voice``), and a
    concurrent reader could see a torn write. It now goes through
    ``json_store.atomic_update`` (per-path thread lock + file lock,
    re-read fresh inside the lock, tmp + fsync + rename), and the
    in-memory cache is refreshed from disk afterwards, so a newer
    concurrent write is picked up rather than overwritten.
    """
    name = name.lower()
    if name not in KNOWN_FLAGS:
        raise ValueError(f"Unknown feature flag: {name}")
    with _lock:
        def _mutate(raw: object) -> tuple[dict[str, bool], dict[str, bool]]:
            current = {str(k): bool(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
            current[name] = bool(enabled)
            return current, dict(current)

        _new_data, _result = atomic_update(OVERRIDES_PATH, _mutate, default={})
        # Refresh the cache from disk (not from our own write alone):
        # another process may have landed a newer write in between.
        _cache.overrides = None
        _cache.stat = None
        _cache.path = None
        return _load()


def clear_override(name: str) -> dict[str, bool]:
    """Remove a runtime override, restoring the env-backed default.

    P3-45: preset undo must restore a flag's prior override state,
    including "no override" when the preset added one — setting the
    flag to the env default is not the same thing (a later env change
    would then be masked by the stale override).
    """
    name = name.lower()
    if name not in KNOWN_FLAGS:
        raise ValueError(f"Unknown feature flag: {name}")
    with _lock:
        def _mutate(raw: object) -> tuple[dict[str, bool], dict[str, bool]]:
            current = {str(k): bool(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
            current.pop(name, None)
            return current, dict(current)

        _new_data, _result = atomic_update(OVERRIDES_PATH, _mutate, default={})
        _cache.overrides = None
        _cache.stat = None
        _cache.path = None
        return _load()


def is_enabled(name: str) -> bool:
    """Single source of truth: override wins, else the env-backed default."""
    name = name.lower()
    overrides = _load()
    if name in overrides:
        return overrides[name]
    return bool(getattr(settings, f"FEATURE_{name.upper()}", False))


def effective_flags() -> dict[str, bool]:
    """Full flag map with overrides applied."""
    base = dict(settings.feature_flags())
    base.update(_load())
    return base


def reset_for_testing() -> None:
    """Clear in-memory overrides (tests only)."""
    with _lock:
        _cache.overrides = None
        _cache.stat = None
        _cache.path = None
