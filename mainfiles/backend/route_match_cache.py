"""Exact-match route cache for FastAPI's included routers (P9-PERF).

FastAPI 0.141 matches a request by walking every candidate of every
included router in registration order. Sangam's shared API router
holds ~1,220 candidates (and the whole table is mounted twice, under
``/api`` and ``/api/v1``), so a late-registered hot route such as
``GET /api/models`` paid a linear scan of ~1,800 ``matches()`` calls
per request — measured 18.3 ms CPU/request on the Phase 9 VM for the
bare routers, vs 0.24 ms for an early-registered route. Every API
call, poll and chat turn paid it.

The first FULL match for a given (scope type, method, path,
root_path) is deterministic while the route table is unchanged:
``APIRoute.matches`` consults only path and method. So the matched
candidate is cached per included-router instance and tried first on
the next identical request; it is re-verified with the same
``matches()`` call FastAPI itself would make, and any non-FULL
result evicts the entry and falls through to the original scan.
The cache is keyed by the router's routes version
(``_get_routes_version``), so adding/removing a route (tests do
this) invalidates every entry. Partial matches (405) and nested
included routers are never cached — the inner router caches its
own candidates.

This touches FastAPI private internals (``_IncludedRouter._match``
and friends), the same surface the startup warm-up in ``main.py``
already depends on. Installation is guarded: if a future FastAPI
drops or renames these internals, :func:`install_route_match_cache`
returns ``False`` and matching behaves exactly as stock FastAPI.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# Bound per-router entries: distinct (method, path) pairs are mostly
# static routes plus parameterised ids; clearing wholesale at the
# bound is simpler and safer than LRU bookkeeping on the hot path.
_MAX_ENTRIES = 4096

_installed = False


def _match_candidate(fr: Any, candidate: Any, scope: dict) -> tuple:
    """Match one candidate exactly as ``_IncludedRouter._match`` does."""
    if isinstance(candidate, fr._IncludedRouter):  # noqa: SLF001
        match, child_scope = candidate.matches(scope)
        return match, child_scope, candidate, None
    if isinstance(candidate.original_route, fr.APIRoute):
        fastapi_scope = fr._get_fastapi_scope(scope)  # noqa: SLF001
        previous = fastapi_scope.get(
            fr._FASTAPI_EFFECTIVE_ROUTE_CONTEXT_KEY, fr._SCOPE_MISSING)  # noqa: SLF001
        fastapi_scope[fr._FASTAPI_EFFECTIVE_ROUTE_CONTEXT_KEY] = candidate  # noqa: SLF001
        try:
            match, child_scope = candidate.original_route.matches(scope)
        finally:
            fr._restore_fastapi_scope_key(  # noqa: SLF001
                scope, fr._FASTAPI_EFFECTIVE_ROUTE_CONTEXT_KEY, previous)  # noqa: SLF001
        return match, child_scope, candidate.original_route, candidate
    match, child_scope = candidate.matches(scope)
    route = candidate.starlette_route or candidate.original_route
    return match, child_scope, route, candidate


def install_route_match_cache() -> bool:
    """Install the cache on ``_IncludedRouter._match``; idempotent.

    Returns True when the cache is active, False when the FastAPI
    internals it needs are unavailable (stock behaviour then).
    """
    global _installed  # noqa: PLW0603 — one-way process install
    if _installed:
        return True
    try:
        import fastapi.routing as fr  # noqa: PLC0415 — guarded private-API probe
        from starlette.routing import Match  # noqa: PLC0415

        included_router = fr._IncludedRouter  # noqa: SLF001
        original_match = included_router._match  # noqa: SLF001
        # Probe every private name the wrapper relies on before
        # patching anything, so a renamed internal degrades to stock
        # matching instead of breaking requests.
        for name in ("_get_fastapi_scope", "_restore_fastapi_scope_key",
                     "_FASTAPI_EFFECTIVE_ROUTE_CONTEXT_KEY", "_SCOPE_MISSING",
                     "APIRoute"):
            getattr(fr, name)
    except Exception as exc:  # noqa: BLE001 — perf only, never fatal
        logger.warning("route match cache unavailable: %s", exc)
        return False

    def cached_match(self: Any, scope: dict) -> tuple:
        try:
            version = self.original_router._get_routes_version()  # noqa: SLF001
        except Exception:  # noqa: BLE001 — unknown table state: stock scan
            return original_match(self, scope)
        cache = getattr(self, "_sangam_match_cache", None)
        if cache is None or cache[0] != version:
            cache = (version, {})
            try:
                self._sangam_match_cache = cache  # noqa: SLF001
            except Exception:  # noqa: BLE001 — uncacheable instance
                return original_match(self, scope)
        entries = cache[1]
        key = (scope.get("type"), scope.get("method"),
               scope.get("path"), scope.get("root_path", ""))
        if key in entries:
            candidate = entries[key]
            if candidate is None:
                # Cached negative: no candidate matched this exact
                # (type, method, path) under this routes version.
                # Unknown-path scans were the remaining ~8 ms CPU
                # request; the version key makes it safe.
                return Match.NONE, {}, None, None
            result = _match_candidate(fr, candidate, scope)
            if result[0] == Match.FULL:
                return result
            entries.pop(key, None)
        result = original_match(self, scope)
        # Cache concrete candidates (route_context present) and
        # negatives; a nested included router caches its own table,
        # and PARTIAL (405) results are never cached.
        if result[0] == Match.NONE or (
                result[0] == Match.FULL and result[3] is not None):
            if len(entries) >= _MAX_ENTRIES:
                entries.clear()
            entries[key] = result[3] if result[0] == Match.FULL else None
        return result

    included_router._match = cached_match  # noqa: SLF001
    _installed = True
    return True
