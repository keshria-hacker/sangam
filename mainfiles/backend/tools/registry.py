"""Tool registry for managing available tools."""
from __future__ import annotations

import logging
from typing import Any

from .schemas import ToolDefinition, tool_definition_to_openai_function

logger = logging.getLogger(__name__)


class ToolRegistry:
    """Central registry for tool definitions."""
    
    def __init__(self):
        self._tools: dict[str, ToolDefinition] = {}
        self._enabled: set[str] = set()
        self._suppress_builtin_autoload = False

    def _ensure_builtin(self) -> None:
        # FIX6 seam: builtin tools used to register as a side effect
        # of importing the tools package; the lazy package (startup
        # speed) removed that, so any registry read before an explicit
        # warm found an empty registry ("Unknown tool" for calculate,
        # no calculator offered). Load builtin once on first read of
        # an empty registry; clear() suppresses re-load so tests and
        # deliberate resets stay empty.
        if self._tools or self._suppress_builtin_autoload:
            return
        self._suppress_builtin_autoload = True
        try:
            from . import builtin  # noqa: F401, PLC0415
        finally:
            self._suppress_builtin_autoload = bool(self._tools)
    
    def register(self, definition: ToolDefinition) -> None:
        """Register a tool definition, exactly once per definition.

        Re-registering the *same* definition object (builtin tools
        auto-register on import and again from
        ``initialize_extensions``) is a no-op — it must neither warn
        nor silently re-enable a tool the user disabled. Registering
        a *different* definition under an existing name is a real
        conflict: it overwrites, with a plain warning. Dynamic
        sources (MCP, connectors, OpenAPI imports) unregister first,
        so they never trip either path.
        """
        existing = self._tools.get(definition.name)
        if existing is definition:
            logger.debug("Keeping existing tool: %s", definition.name)
            return
        if existing is not None:
            logger.warning(
                "Tool '%s' was replaced by a different definition with "
                "the same name", definition.name)
        self._tools[definition.name] = definition
        self._enabled.add(definition.name)
        # DEBUG, not INFO: dozens of these flooded the startup window and
        # made a healthy start look broken (2026-12-15 laptop photo).
        # The startup summary counts carry the signal.
        logger.debug("Registered tool: %s", definition.name)
    
    def unregister(self, name: str) -> bool:
        """Unregister a tool."""
        if name in self._tools:
            del self._tools[name]
            self._enabled.discard(name)
            logger.debug("Unregistered tool: %s", name)
            return True
        return False
    
    def get(self, name: str) -> ToolDefinition | None:
        """Get a tool definition by name."""
        self._ensure_builtin()
        return self._tools.get(name)
    
    def get_enabled(self) -> list[ToolDefinition]:
        """Get all enabled tool definitions."""
        self._ensure_builtin()
        return [self._tools[name] for name in self._enabled if name in self._tools]
    
    def enable(self, name: str) -> bool:
        """Enable a tool."""
        if name in self._tools:
            self._enabled.add(name)
            return True
        return False
    
    def disable(self, name: str) -> bool:
        """Disable a tool."""
        if name in self._enabled:
            self._enabled.remove(name)
            return True
        return False
    
    def is_enabled(self, name: str) -> bool:
        """Check if a tool is enabled."""
        self._ensure_builtin()
        return name in self._enabled and name in self._tools

    def list_all(self) -> list[str]:
        """List all registered tool names."""
        self._ensure_builtin()
        return list(self._tools.keys())
    
    def to_openai_functions(self) -> list[dict[str, Any]]:
        """Convert enabled tools to OpenAI function format."""
        return [tool_definition_to_openai_function(t) for t in self.get_enabled()]
    
    def clear(self) -> None:
        """Clear all tools."""
        self._tools.clear()
        self._enabled.clear()
        self._suppress_builtin_autoload = True


def is_tool_retryable(name: str | None) -> bool:
    """Whether a failed call to ``name`` may be retried manually from Chat (SG-0378, D-CR-6/D-CR-7).

    The gate is the same as the executor's bounded automatic retries
    (D-AB-3, SG-0273): the tool must be known, enabled, and read-only.
    Mutating tools are never retryable — a failed write may have
    partially applied, and a retry could apply it twice.
    """
    if not name:
        return False
    definition = registry.get(name)
    return definition is not None and bool(definition.read_only) and registry.is_enabled(name)


# Global registry instance
registry = ToolRegistry()
