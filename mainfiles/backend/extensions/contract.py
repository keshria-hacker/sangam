"""Extension contract — the versioned public surface for Sangam extensions.

SG-0172 (D-EXT-1). Sangam already had extension *machinery* (the manifest
and registry in this package, the ``/extensions`` API, the Library >
Extensions UI), but nothing stated which ``backend.*`` imports are stable
and which are internal. This module is that statement, versioned so an
extension can declare the contract it was written against.

Stable (the public surface)
    The import roots in :data:`PUBLIC_SURFACE`. Within a major contract
    version these only ever grow additively: a name listed here keeps
    working with the same meaning. An extension that imports only from
    these roots keeps working across minor releases.

Internal (everything else under ``backend.*``)
    May change or disappear without notice. An extension that imports
    from anywhere else is using a hidden internal import, and the guard
    test ``tests/test_extension_contract.py`` fails on it.

Versioning policy
    ``CONTRACT_VERSION`` follows strict MAJOR.MINOR.PATCH (the same rule
    as extension manifests). Additive additions bump MINOR; a removal or
    a meaning change bumps MAJOR and is recorded in
    ``docs/extensions/CONTRACT.md``. The running server declares the
    contract version it speaks on ``GET /api/extensions`` as the additive
    ``contract_version`` field.

What this contract does NOT cover
    There is no plugin marketplace and no dynamic code loading from
    untrusted sources: extensions are shipped source, loaded by import.
    The worked example is ``backend.extensions.examples.hello_extension``.
"""
from __future__ import annotations

from .manifest import SEMVER_RE

__all__ = ["CONTRACT_VERSION", "PUBLIC_SURFACE", "is_public_import"]

#: The contract version extensions are written against. Strict semver.
CONTRACT_VERSION = "1.0.0"

#: Allowlisted public import roots. An extension may import any name
#: from these modules (and their submodules, where the name is part of
#: the documented surface); anything else under ``backend.*`` is internal.
#: Each entry names the stable capability it exposes.
PUBLIC_SURFACE: dict[str, str] = {
    # Manifests, the registry, initialisation, and this contract itself.
    "backend.extensions": "ExtensionManifest, ExtensionKind, ExtensionRegistry, "
    "initialize_extensions, is_initialized, CONTRACT_VERSION, PUBLIC_SURFACE",
    # Capability manifests, the error envelope, and pagination.
    "backend.contracts": "CapabilityManifest, capability_manifest_from_extension, "
    "error_envelope, paginate, PaginationParams",
    # Tool definitions (the shape a tool declares).
    "backend.tools.schemas": "ToolDefinition",
    # The tool registry an extension registers its tools into.
    "backend.tools.registry": "ToolRegistry, registry",
    # Skill definitions and the skill registry.
    "backend.skills.registry": "SkillDefinition, get_registry",
    # Read-only feature-flag queries.
    "backend.feature_flags": "is_enabled, effective_flags",
}

# Sanity: the contract version itself must satisfy the manifest semver rule.
assert SEMVER_RE.match(CONTRACT_VERSION), f"bad CONTRACT_VERSION: {CONTRACT_VERSION!r}"


def is_public_import(module_name: str) -> bool:
    """True when ``module_name`` is inside the public surface.

    ``backend.extensions`` covers its submodules (``backend.extensions.
    manifest`` etc.); ``backend.contracts`` is a single module, so only
    the exact name matches. Non-``backend`` modules are outside this
    contract's scope and are reported as not public here — the guard test
    only polices ``backend.*`` imports.
    """
    if not module_name.startswith("backend."):
        return False
    for root in PUBLIC_SURFACE:
        if module_name == root or module_name.startswith(root + "."):
            return True
    return False
