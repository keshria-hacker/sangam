"""Tools package - Tool execution infrastructure.

FIX6-SPEED: lazy package (PEP 562). Importing a light submodule
(``tools.charts`` from eager chat routes, ``tools.registry`` /
``tools.schemas`` from providers) used to execute this package
first, which imported ``builtin`` (58 KB + feature/surface/undo
tools + motion/vision) and ``executor`` (+ hooks) — ~360 ms
cumulative of the ~2.6 s CPU startup import, before first paint,
for tools no first-paint surface runs. Names below resolve on
first attribute access exactly as before; ``register_builtin_tools``
still auto-registers when ``builtin`` itself is imported, and the
chat/tool paths import it explicitly before reading the registry
(providers stream, chats tool-retry, first-chat background warm).
"""
from __future__ import annotations

import importlib
from typing import Any

# Light submodule: `from backend.tools import registry` must keep
# giving the registry INSTANCE (it shadowed the submodule before
# the lazy package), not the module.
from .registry import registry  # noqa: E402,F401

_LAZY: dict[str, str] = {
    "register_builtin_tools": ".builtin",
    "ToolExecutionError": ".executor",
    "ToolExecutor": ".executor",
    "ToolTimeoutError": ".executor",
    "ToolValidationError": ".executor",
    "executor": ".executor",
    "ToolRegistry": ".registry",
    "ToolCall": ".schemas",
    "ToolDefinition": ".schemas",
    "ToolResult": ".schemas",
    "tool_definition_to_anthropic_tool": ".schemas",
    "tool_definition_to_openai_function": ".schemas",
    "validate_tool_arguments": ".schemas",
}

__all__ = [
    "ToolCall",
    "ToolDefinition",
    "ToolExecutionError",
    "ToolExecutor",
    "ToolRegistry",
    "ToolResult",
    "ToolTimeoutError",
    "ToolValidationError",
    "executor",
    "register_builtin_tools",
    "registry",
    "tool_definition_to_anthropic_tool",
    "tool_definition_to_openai_function",
    "validate_tool_arguments",
]


def __getattr__(name: str) -> Any:
    module_name = _LAZY.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module_name, __name__), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_LAZY))
