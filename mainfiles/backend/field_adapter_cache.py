"""Shared TypeAdapter cache for FastAPI route-field construction (P10-PERF).

Cold-start profile (2026-12-13, base ``93237838``): ``import
backend.main`` cost ~5.1 s CPU (median of 5, interleaved A/B on the
Phase 10 VM), and cProfile attributed ~46% of it to FastAPI route
registration — 1,313 ``add_api_route`` calls. Inside that, every
route parameter and every dependency parameter builds a fresh
pydantic ``TypeAdapter`` via ``ModelField.__post_init__``: 2,836
fields, but only 817 distinct (mode, config, annotation, metadata,
attributes) combinations. The single most repeated field is the
auth dependency's ``authorization: str | None = None`` header,
rebuilt 1,179 times — once per authenticated route. Identical
inputs produce identical adapters, and a ``TypeAdapter`` is
stateless for validate/dump (pydantic's own docs recommend building
once and reusing), so sharing one adapter per distinct field
definition is behaviour-identical: each ``ModelField`` keeps its own
``field_info`` (alias, default, description), only the compiled
validator/serializer is shared.

Measured with this cache (same interleaved A/B): import CPU median
5.35 s -> 4.32 s (-19%, both caches), peak RSS 149.1 MB -> 144.3 MB;
spawn-to-/health wall median 6.34 s -> 5.52 s (5 interleaved pairs,
contended VM). The typed
signature cache below removes the repeated ``inspect`` annotation
resolution for the same dependency callables (the auth dependency
alone is analysed once per route).

This touches FastAPI private internals (``fastapi._compat.v2``
``ModelField.__post_init__`` and ``fastapi.dependencies.utils``
``get_typed_signature``), the same surface the P9-PERF route-match
cache already depends on. Installation is guarded: if a future
FastAPI drops or renames these internals, :func:`install_field_caches`
returns ``False`` and construction behaves exactly as stock FastAPI.
Any field whose definition cannot be frozen into a hashable key
(unhashable default, exotic metadata) also falls back to the stock
path for that field only.

P20-PERF adds a third cache on the same surface: shared-dependency
analysis (``get_dependant``). Profile (base ``2acee703``): importing
``backend.main`` re-analysed the shared auth dependency and every
other shared dependency once per route — 1,998 repeat calls for 269
distinct (callable, name, scopes, use_cache, scope, path-param
names) definitions. A sub-dependant is a pure function of exactly
those inputs (the path itself only matters through its param names,
which decide path-vs-query classification for the dependency and,
transitively, its nested dependencies — hence the full name set in
the key, not just the direct params). Hits return a shallow copy
with ``path`` corrected to the current route, because
``solve_dependencies`` reads ``sub_dependant.path`` when rebuilding
an overridden dependency; the shared param/dependency lists are
read-only after construction in FastAPI (the one mutation site,
parameterless-dependency insertion, targets the top-level endpoint
dependant, which is never cached: ``name is None`` with
``scope="function"``). Interleaved A/B on the shared VM: import CPU
median 4.26 s -> 4.11 s (dep2 lower in every pair), RSS unchanged,
OpenAPI document byte-identical (sha256 prefix ``8cc34f2d`` both
ways, 2,330 paths).
"""

from __future__ import annotations

import copy
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

# Distinct field definitions in the whole app number in the hundreds;
# the bound only guards against a pathological dynamic-route caller
# growing the cache without limit. Clearing wholesale is safe: a
# cleared entry is simply rebuilt on next use.
_MAX_ENTRIES = 8192

_installed = False
_adapter_cache: dict[Any, Any] = {}
_signature_cache: dict[Any, Any] = {}
_dependant_cache: dict[Any, Any] = {}


def _freeze(value: Any) -> Any:
    """Freeze a field-definition value into a hashable key part.

    Dict order is preserved (``FieldInfo.asdict`` builds its dicts in
    a fixed order), so equal definitions freeze equal; if a future
    pydantic changed that order, keys would merely miss the cache,
    never collide. Unhashable leaves raise ``TypeError`` and the
    caller falls back to stock construction.
    """
    if isinstance(value, dict):
        return tuple((key, _freeze(item)) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_freeze(item) for item in value)
    hash(value)
    return value


def cache_stats() -> dict[str, int]:
    """Entry counts, for tests and diagnostics."""
    return {
        "adapters": len(_adapter_cache),
        "signatures": len(_signature_cache),
        "dependants": len(_dependant_cache),
    }


def install_field_caches() -> bool:  # noqa: PLR0915 — one guarded install, read top-down
    """Install both caches; idempotent.

    Returns True when the caches are active, False when the FastAPI
    internals they need are unavailable (stock behaviour then).
    Must run before route modules are imported to cover their fields;
    importing this module installs it (below), and ``backend.api``
    imports it first thing, before ``backend.main``'s other routers.
    """
    global _installed  # noqa: PLW0603 — one-way process install
    if _installed:
        return True
    if os.environ.get("SANGAM_FIELD_CACHE") == "0":
        # Operator kill switch / A-B measurement toggle: stock
        # FastAPI construction, no patching at all.
        return False
    try:
        import fastapi.dependencies.utils as dep_utils  # noqa: PLC0415
        from fastapi import routing  # noqa: PLC0415
        from fastapi._compat import v2 as compat_v2  # noqa: PLC0415

        model_field = compat_v2.ModelField
        original_post_init = model_field.__post_init__
        asdict = compat_v2.asdict
        original_signature = dep_utils.get_typed_signature
        original_dependant = dep_utils.get_dependant
        get_path_param_names = dep_utils.get_path_param_names
        # routing imported get_dependant by name; both bindings must
        # be the same function or the cache would miss route builds.
        if routing.get_dependant is not original_dependant:
            raise AttributeError("fastapi.routing.get_dependant diverged")  # noqa: TRY301 — probe failure degrades to stock
        # Probe the attributes the wrappers rely on before patching
        # anything, so a renamed internal degrades to stock FastAPI
        # instead of breaking route registration.
        probe = model_field.__dataclass_fields__
        for name in ("field_info", "name", "mode", "config"):
            if name not in probe:
                raise AttributeError(f"ModelField.{name} missing")  # noqa: TRY301 — probe failure degrades to stock
    except Exception as exc:  # noqa: BLE001 — perf only, never fatal
        logger.warning("field adapter cache unavailable: %s", exc)
        return False

    def cached_post_init(self: Any) -> None:
        try:
            key = (
                self.mode,
                _freeze(self.config),
                _freeze(asdict(self.field_info)),
            )
            hash(key)
        except Exception:  # noqa: BLE001 — unfreezable field: stock path
            original_post_init(self)
            return
        adapter = _adapter_cache.get(key)
        if adapter is not None:
            self._type_adapter = adapter  # noqa: SLF001
            return
        original_post_init(self)
        if len(_adapter_cache) >= _MAX_ENTRIES:
            _adapter_cache.clear()
        _adapter_cache[key] = self._type_adapter  # noqa: SLF001

    def cached_signature(call: Any) -> Any:
        # The typed signature of a callable is a pure function of the
        # callable (its annotations resolved in its module globals);
        # FastAPI only reads the returned Signature. Unhashable
        # callables take the stock path.
        try:
            return _signature_cache[call]
        except KeyError:
            signature = original_signature(call)
            if len(_signature_cache) >= _MAX_ENTRIES:
                _signature_cache.clear()
            _signature_cache[call] = signature
            return signature
        except TypeError:
            return original_signature(call)

    def cached_dependant(*, path: Any, call: Any, name: Any = None,  # noqa: PLR0913 — mirrors FastAPI's signature
                         own_oauth_scopes: Any = None,
                         parent_oauth_scopes: Any = None,
                         use_cache: Any = True, scope: Any = None) -> Any:
        # The top-level endpoint dependant (name None, scope
        # "function") is never cached: FastAPI inserts parameterless
        # dependencies into its list after construction.
        if name is None and scope == "function":
            return original_dependant(
                path=path, call=call, name=name,
                own_oauth_scopes=own_oauth_scopes,
                parent_oauth_scopes=parent_oauth_scopes,
                use_cache=use_cache, scope=scope)
        try:
            key = (
                call, name, tuple(own_oauth_scopes or ()),
                tuple(parent_oauth_scopes or ()), use_cache, scope,
                frozenset(get_path_param_names(path)),
            )
            hash(key)
        except Exception:  # noqa: BLE001 — unhashable: stock path
            return original_dependant(
                path=path, call=call, name=name,
                own_oauth_scopes=own_oauth_scopes,
                parent_oauth_scopes=parent_oauth_scopes,
                use_cache=use_cache, scope=scope)
        cached = _dependant_cache.get(key)
        if cached is not None:
            # Shallow copy with this route's path: solve_dependencies
            # rebuilds overridden dependencies from sub_dependant.path,
            # and the shared lists are read-only after construction.
            dependant = copy.copy(cached)
            dependant.path = path
            return dependant
        dependant = original_dependant(
            path=path, call=call, name=name,
            own_oauth_scopes=own_oauth_scopes,
            parent_oauth_scopes=parent_oauth_scopes,
            use_cache=use_cache, scope=scope)
        if len(_dependant_cache) >= _MAX_ENTRIES:
            _dependant_cache.clear()
        _dependant_cache[key] = copy.copy(dependant)
        return dependant

    model_field.__post_init__ = cached_post_init  # noqa: SLF001
    dep_utils.get_typed_signature = cached_signature
    dep_utils.get_dependant = cached_dependant
    routing.get_dependant = cached_dependant
    _installed = True
    return True


# Install on import: ``backend.api`` imports this module before any
# route module, which is the only ordering that covers every field.
# Idempotent and guarded; SANGAM_FIELD_CACHE=0 leaves stock FastAPI.
install_field_caches()
