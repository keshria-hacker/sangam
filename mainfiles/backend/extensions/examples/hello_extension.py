"""Hello extension — the minimal worked example for the extension contract.

SG-0172 (D-EXT-2). A read-only tool that answers with a fixed greeting.
It exists to prove the contract end to end: an extension written using
only the public surface (see ``backend.extensions.contract``) can be
registered, listed, enabled, and disabled through the same machinery
every built-in tool uses, with no hidden internal imports.

An extension is just a module with a ``register_example``-style entry
point that takes the registries it needs. It must NOT import anything
under ``backend.*`` outside ``PUBLIC_SURFACE`` — the guard test
``tests/test_extension_contract.py`` scans this file's imports and
fails the suite if a hidden import appears.

No I/O, no network, no side effects: the handler is a pure function of
its (empty) arguments, so loading this extension can never touch user
data or the filesystem.
"""
from __future__ import annotations

from backend.extensions import ExtensionManifest
from backend.extensions.contract import CONTRACT_VERSION
from backend.tools.schemas import ToolDefinition

__all__ = ["TOOL", "MANIFEST", "hello", "register_example"]

TOOL_NAME = "hello_extension"


def hello() -> str:
    """Return the fixed greeting. Pure: no I/O, no state."""
    return "Hello from the Sangam extension contract!"


TOOL = ToolDefinition(
    name=TOOL_NAME,
    description="Example extension tool: returns a fixed greeting. "
    "Demonstrates the extension contract (SG-0172).",
    parameters={"type": "object", "properties": {}},
    handler=hello,
    safety_level="safe",
    read_only=True,
    category="general",
)

MANIFEST = ExtensionManifest(
    name=f"tool:{TOOL_NAME}",
    version=CONTRACT_VERSION,
    kind="tool",
    description="Example extension: a read-only greeting tool.",
    entrypoint="backend.extensions.examples.hello_extension:hello",
)


def register_example(tool_registry, extension_registry) -> ExtensionManifest:
    """Register the example tool through the public surface only.

    ``tool_registry`` is ``backend.tools.registry.registry`` and
    ``extension_registry`` is ``backend.extensions.extensions`` (or an
    isolated :class:`ExtensionRegistry` in tests). Registering the tool
    first means ``initialize_extensions()`` projects it into the
    extension registry itself, so this function only registers the
    manifest explicitly when the tool was not already projected.
    Returns the extension manifest.
    """
    tool_registry.register(TOOL)
    existing = extension_registry.get(MANIFEST.name)
    if existing is None:
        extension_registry.register_tool_definition(TOOL)
        return extension_registry.get(MANIFEST.name)
    return existing
