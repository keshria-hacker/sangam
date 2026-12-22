"""agent_runtime/tool_registry.py — pi layer 3: the tool registry seam (P3-21).

pi-agent-core defines the tool contract and implements no tools; the
tools themselves live behind a registry. Sangam already had both
halves — ``tools.registry`` (definitions) and ``tools.executor``
(hooks + execution) — but the agent loop reached past them with two
module-level helpers (``_tools_schema`` / ``_execute_tool`` in
``code_agent.py``) that each re-derived the wiring inline. This module
is the seam: :class:`AgentToolRegistry` binds one underlying
``ToolRegistry`` to one ``ToolExecutor`` (same hooks, same generous
backstop timeout the loop used) and is the single place that answers
"what tools exist", "what do they look like to the model", and "run
one".

``code_agent._tools_schema`` / ``_execute_tool`` are now thin
delegates to the module-level default registry, so the tests that
monkeypatch those names keep working. The loop's new turn contract
(``loop_core.LoopCore``) is built from a registry instance, and a
test can inject a restricted one — a tool dropped from the registry
is refused by the contract even when the loop's allowed list names
it, which is the non-vacuity seam for this batch.

Execution never invents a result: an unknown name, a disabled tool,
or a failed validation comes back as an ``{"error": ...}`` dict, the
same shape the loop has always consumed.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

logger = logging.getLogger(__name__)

# The executor timeout is a backstop only (handler-level timeouts
# still apply); generous on purpose — previously there was none.
_DEFAULT_EXECUTOR_TIMEOUT = 300.0


class AgentToolRegistry:
    """One tool registry + its executor, behind the loop's API.

    ``registry`` defaults to the global ``tools.registry``; pass a
    dedicated ``ToolRegistry`` to scope a run to a subset of tools
    (the loop's contract is built from exactly this object, so a
    tool absent here is uncallable in that run).
    """

    def __init__(self, registry: Any = None) -> None:
        if registry is None:
            from backend.tools.registry import registry as _global_registry  # noqa: PLC0415 — lazy: the tools package is imported when a registry is first built, keeping this module light

            registry = _global_registry
        self._registry = registry
        self._executor: Any = None

    # ------------------------------------------------------------ queries
    def has(self, name: str) -> bool:
        """True when a definition with this name is registered."""
        return self._registry.get(name) is not None

    def is_enabled(self, name: str) -> bool:
        return bool(self._registry.is_enabled(name))

    def names(self) -> list[str]:
        """All registered tool names (enabled or not)."""
        return list(self._registry.list_all())

    def definition(self, name: str) -> Any | None:
        return self._registry.get(name)

    # ------------------------------------------------- cost / safety (P3-63)
    def tool_cost_tier(self, name: str) -> str:
        """The declared cost tier for a tool (``free`` / ``compute`` /
        ``llm`` / ``gpu``). Unregistered tools report ``free`` — a
        tier is never guessed; the default is the cheapest claim."""
        tool = self._registry.get(name)
        tier = getattr(tool, "cost_tier", None) if tool is not None else None
        return tier if tier in {"free", "compute", "llm", "gpu"} else "free"

    def tool_safety_level(self, name: str) -> str:
        """The already-declared destructiveness for a tool
        (``safe`` / ``caution`` / ``destructive``)."""
        tool = self._registry.get(name)
        level = getattr(tool, "safety_level", None) if tool is not None else None
        return level if level in {"safe", "caution", "destructive"} else "safe"

    # ------------------------------------------------------------ schemas
    def schema(self, name: str) -> dict | None:
        """The OpenAI function entry for one tool, or None."""
        tool = self._registry.get(name)
        if tool is None:
            return None
        return {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }

    def schemas(self, names: list[str]) -> list[dict]:
        """OpenAI function entries for the named tools, in order.

        Unknown names are skipped silently (same as the old
        ``_tools_schema``): the contract, not the schema list, is
        what refuses a call to a tool that is not there.
        """
        out = []
        for name in names:
            entry = self.schema(name)
            if entry is not None:
                out.append(entry)
        return out

    # ---------------------------------------------------------- execution
    @property
    def executor(self) -> Any:
        """The bound executor (created lazily, one per registry)."""
        if self._executor is None:
            # Lazy imports: the hook/executor imports are deferred so
            # importing this module stays cheap.
            from backend.hooks import default_guard_registry  # noqa: PLC0415
            from backend.tools.executor import ToolExecutor  # noqa: PLC0415

            self._executor = ToolExecutor(
                tool_registry=self._registry,
                hooks=default_guard_registry(),
                default_timeout=_DEFAULT_EXECUTOR_TIMEOUT)
        return self._executor

    async def execute(self, name: str, args: dict) -> dict:
        """Execute one tool via the bound executor (hook layer included).

        Returns the handler's dict unchanged when available, so the
        loop's tool messages keep their previous shape; failures
        become ``{"error": ...}`` dicts, as before.
        """
        # Lazy import: same reason as the executor property.
        from backend.tools.schemas import ToolCall  # noqa: PLC0415

        result = await self.executor.execute(
            ToolCall(id=f"call-{uuid.uuid4().hex[:12]}", name=name,
                     arguments=dict(args)))
        if isinstance(result.data, dict):
            return result.data
        if result.is_error:
            return {"error": result.error or result.content}
        return {"result": result.content}

    def check(self, contract: Any, name: str) -> tuple[str, str]:
        """Check one tool name against a frozen ``TurnContract``.

        Returns the contract's own ``(status, detail)`` — ``"ok"``,
        ``"unavailable"`` (required but not in the frozen set: stop,
        never substitute), or ``"denied"`` — so the loop never
        re-implements the refusal decision.
        """
        return contract.check(name)


# The loop's default registry (the global tool registry). The
# ``code_agent`` delegates call through this instance.
default_registry = AgentToolRegistry()
