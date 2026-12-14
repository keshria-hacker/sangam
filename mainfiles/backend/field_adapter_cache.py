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

P21-PERF adds a fourth cache on the same surface: parameter
analysis (``analyze_param``). Profile (base ``fd52bdd6``):
``analyze_param`` ran 4,312 times during ``import backend.main``
(0.53 s CPU of a ~4.0 s median) for 3,011 distinct (name,
annotation, default, is-path) definitions — the auth header and
common ``limit: int = 50`` shapes rebuilt per route, each rebuild
re-running ``create_model_field``. A ``ParamDetails`` is a pure
function of those four inputs: scalar defaults key by (type,
value) so ``True`` never collides with ``1``; every other default
(``FieldInfo``, ``Depends``, mutable) keys by identity with a
strong reference held in the entry, so an id can never be reused
by a different object while cached, and a ``FieldInfo`` reused
under a different name misses exactly as stock re-derives its
alias. Hits return a shallow copy of the ``ParamDetails`` sharing
the ``ModelField`` — the same sharing the P20 dependant cache
already gives dependency params, and FastAPI never mutates a
field after ``analyze_param`` builds it (its only field mutations
are inside ``analyze_param`` itself; OpenAPI/solve read only).
Failures are never cached: an asserting definition raises on
every call, as stock. ``SANGAM_ANALYZE_CACHE=0`` disables just
this cache (the master ``SANGAM_FIELD_CACHE=0`` disables all).
Interleaved A/B on the shared VM (9 pairs, order alternated):
import CPU median 3.97 s -> 3.86 s, mean 4.02 s -> 3.93 s, RSS
unchanged (~148 MB), 3,011 param entries at full import, OpenAPI
byte-identical (sha256 prefix ``5ce5354c``, 2,330 paths).

P22-PERF adds two more measured repeats on the same surface.
(1) The adapter key included the field alias, but pydantic drops a
standalone field's ``alias``/``validation_alias``/
``serialization_alias`` when building the ``TypeAdapter`` (the
core-schema metadata is empty; title/description/examples DO reach
it and stay in the key) — 199 of 848 adapters at full import
differed only by alias, so those attributes are stripped from the
key (``SANGAM_ADAPTER_ALIAS_CACHE=0`` restores the exact key). Each
``ModelField`` keeps its own ``field_info``, so alias/default/
OpenAPI title behaviour is unchanged. (2) ``get_path_param_names``
re-ran its regex 3,883 times for 1,176 distinct paths during
import; results are cached by path and returned as a fresh set, so
caller mutation cannot leak (``SANGAM_PATH_PARAM_CACHE=0`` disables
just this cache).
"""

from __future__ import annotations

import copy
import inspect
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
# Values are (default_ref, ParamDetails): holding the default keeps
# identity-keyed entries from ever matching a recycled id.
_param_cache: dict[Any, Any] = {}
_path_param_cache: dict[str, frozenset] = {}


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
        "params": len(_param_cache),
        "path_params": len(_path_param_cache),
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
        from fastapi import utils as fastapi_utils  # noqa: PLC0415
        from fastapi._compat import v2 as compat_v2  # noqa: PLC0415

        model_field = compat_v2.ModelField
        original_post_init = model_field.__post_init__
        asdict = compat_v2.asdict
        original_signature = dep_utils.get_typed_signature
        original_dependant = dep_utils.get_dependant
        original_analyze = dep_utils.analyze_param
        original_path_params = dep_utils.get_path_param_names
        # routing imported get_dependant by name; both bindings must
        # be the same function or the cache would miss route builds.
        if routing.get_dependant is not original_dependant:
            raise AttributeError("fastapi.routing.get_dependant diverged")  # noqa: TRY301 — probe failure degrades to stock
        if fastapi_utils.get_path_param_names is not original_path_params:
            raise AttributeError("fastapi.utils.get_path_param_names diverged")  # noqa: TRY301 — probe failure degrades to stock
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

    path_param_cache_on = os.environ.get("SANGAM_PATH_PARAM_CACHE") != "0"

    def cached_path_params(path: Any) -> set:
        # Pure function of the path string; a fresh set per call, so
        # a caller mutating its result cannot poison the cache.
        if not path_param_cache_on or not isinstance(path, str):
            return original_path_params(path)
        hit = _path_param_cache.get(path)
        if hit is None:
            hit = frozenset(original_path_params(path))
            if len(_path_param_cache) >= _MAX_ENTRIES:
                _path_param_cache.clear()
            _path_param_cache[path] = hit
        return set(hit)

    strip_alias = os.environ.get("SANGAM_ADAPTER_ALIAS_CACHE") != "0"

    def cached_post_init(self: Any) -> None:
        try:
            frozen = _freeze(asdict(self.field_info))
            if strip_alias:
                # P22-PERF: pydantic drops these for a standalone
                # field (see module docstring); they cannot change
                # the adapter, only fragment the cache.
                frozen = tuple(
                    (name, tuple(
                        (attr, value) for attr, value in part
                        if attr not in ("alias", "validation_alias",
                                        "serialization_alias")))
                    if name == "attributes" else (name, part)
                    for name, part in frozen)
            key = (self.mode, _freeze(self.config), frozen)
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
                frozenset(cached_path_params(path)),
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

    def cached_analyze(*, param_name: Any, annotation: Any,
                       value: Any, is_path_param: Any) -> Any:
        # Key design in the module docstring (P21-PERF). Anything
        # unhashable (exotic annotation) takes the stock path.
        if value is inspect.Signature.empty:
            value_key: Any = ("empty",)
        elif isinstance(value, float):
            # repr keeps -0.0 distinct from 0.0 (== and hash-equal).
            value_key = (float, repr(value))
        elif isinstance(value, (type(None), bool, int, str)):
            value_key = (type(value), value)
        else:
            value_key = ("id", id(value))
        try:
            key = (param_name, annotation, value_key, is_path_param)
            hash(key)
        except Exception:  # noqa: BLE001 — unhashable: stock path
            return original_analyze(
                param_name=param_name, annotation=annotation,
                value=value, is_path_param=is_path_param)
        hit = _param_cache.get(key)
        if hit is not None:
            return copy.copy(hit[1])
        # Failures propagate uncached, exactly as stock raises.
        details = original_analyze(
            param_name=param_name, annotation=annotation,
            value=value, is_path_param=is_path_param)
        if len(_param_cache) >= _MAX_ENTRIES:
            _param_cache.clear()
        _param_cache[key] = (value, details)
        return copy.copy(details)

    model_field.__post_init__ = cached_post_init  # noqa: SLF001
    dep_utils.get_path_param_names = cached_path_params
    fastapi_utils.get_path_param_names = cached_path_params
    dep_utils.get_typed_signature = cached_signature
    dep_utils.get_dependant = cached_dependant
    routing.get_dependant = cached_dependant
    if os.environ.get("SANGAM_ANALYZE_CACHE") != "0":
        # get_dependant resolves analyze_param as a module global,
        # so this one binding covers every route build.
        dep_utils.analyze_param = cached_analyze
    _installed = True
    return True


# Install on import: ``backend.api`` imports this module before any
# route module, which is the only ordering that covers every field.
# Idempotent and guarded; SANGAM_FIELD_CACHE=0 leaves stock FastAPI.
install_field_caches()
