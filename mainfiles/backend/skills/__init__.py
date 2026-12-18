"""skills — modular skill definitions and execution router. Skills are loaded
from YAML-front-matter SKILL.md files under config/skills/ and executed via
a LiteLLM-backed router.

FIX6-SPEED: lazy package (PEP 562). ``backend.main`` mounts the
skills router at startup, so importing this package used to pull
the registry (YAML skill scan machinery) and router/executor
(~130 ms cumulative) before first paint, although no skill runs
until a /skills request. Names resolve on first access as before.
"""
from __future__ import annotations

import importlib
from typing import Any

_LAZY: dict[str, str] = {
    "SkillRegistry": ".registry",
    "get_registry": ".registry",
    "SkillRouter": ".router",
    "get_router": ".router",
}

__all__ = [
    "SkillRegistry",
    "SkillRouter",
    "get_registry",
    "get_router",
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
