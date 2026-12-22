"""agent_runtime/loop_core.py — pi layer 2: the loop core seam (P3-21).

pi-agent-core is the agent runtime that defines the contract and
implements no tools: tool execution, validation, state, event
streaming are the contract, and the tools themselves are injected.
Sangam's ``run_agent`` is the loop, and it already had the pieces —
the frozen per-turn contract (``TurnContract`` in ``loop.py``), the
tool-call planner (``plan_tool_calls``), the circuit breaker — but
the dispatch decision (may this call run?) was an inline ``in`` test
on a list, so nothing stopped the loop from calling a tool the
registry did not have.

:class:`LoopCore` is the seam that owns that decision. It holds one
:class:`AgentToolRegistry`, freezes one ``TurnContract`` per turn
(:meth:`begin_turn`), and answers every dispatch question from the
frozen contract — never from a live list. It calls no provider and
executes no tool: the provider adapter and the registry are injected,
and the loop drives them. That is the whole pi layering in one
sentence: provider adapter → loop core → tool registry, with the
core in the middle owning the contract.

Semantics (D-P321-2): ``run_agent`` has no required tools, so a turn
freezes ``required = []``, ``offered = allowed ∩ registered``,
``executable = offered``. A tool the loop allows but the registry
does not have is refused at call time with the exact legacy message
— the refusal comes from the contract, and a test that drops a tool
from the registry proves the seam is live (a bypass would execute
it). ``plan_calls`` is ordering-only: a planning error falls back to
the original call order instead of gating the turn, so planning can
never change what runs, only the order it is considered in.
"""
from __future__ import annotations

import logging
from typing import Any

from .loop import PlannedCall, TurnContract, plan_tool_calls
from .tool_registry import AgentToolRegistry
from .tool_selection import DEFAULT_MAX_TOOLS_PER_TURN, select_tools

logger = logging.getLogger(__name__)

# The refusal the loop has always yielded for a tool that is not
# available in the run. Kept byte-identical so the contract seam
# changes where the decision is made, never what the model sees.
UNAVAILABLE_DETAIL = "This tool is unavailable for the current Agent run."


def _field(obj: Any, name: str, default: Any = None) -> Any:
    """Read a field from a dict-like or attribute-style LLM object
    (same helper as ``code_agent._field`` — the loop core must not
    import the loop file, so the small helper lives here too)."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    getter = getattr(obj, "get", None)
    if callable(getter):
        try:
            return getter(name, default)
        except Exception:  # noqa: BLE001
            pass
    return getattr(obj, name, default)


class LoopCore:
    """The turn contract + dispatch planning for one agent run.

    One instance per ``run_agent`` invocation: ``begin_turn`` freezes
    the contract from the run's allowed list and this core's registry,
    and every tool call in the turn is checked against that frozen
    snapshot — later registry changes cannot widen a turn.
    """

    def __init__(self, *, registry: AgentToolRegistry | None = None) -> None:
        self.registry = registry if registry is not None \
            else AgentToolRegistry()
        self.contract: TurnContract | None = None
        # P3-34: the last per-turn tool selection (``select_tools``
        # result dict), or None before the first selection. The loop
        # records it on the run step, so the selection is explainable
        # after the run, not just at selection time.
        self.last_selection: dict | None = None

    # ------------------------------------------------------------- turn
    def select_for_turn(
        self, query: str, allowed_tools: list[str],
        *, max_tools: int = DEFAULT_MAX_TOOLS_PER_TURN,
        selector: Any = None,
    ) -> dict:
        """Narrow the allowed list to the relevant subset for a turn.

        P3-34 (D-P334-2): the selection narrows ``offered`` further
        by relevance; the contract (``begin_turn``) still enforces
        the ceiling, so a selected tool the registry does not have
        is still refused, never executed. ``selector`` is an
        injectable ``select_tools``-shaped callable
        (``(query, candidates, max_tools=...) -> selection dict``)
        for tests; the default is the real embedding match over the
        registry's tool descriptions. The result is stored on
        ``last_selection``.
        """
        candidates = []
        for name in allowed_tools or []:
            tool = self.registry.definition(name)
            description = ""
            if tool is not None:
                description = str(getattr(tool, "description", "") or "")
            candidates.append({"name": name, "description": description})
        if selector is not None:
            selection = selector(query, candidates, max_tools=max_tools)
            if isinstance(selection, dict) and selection.get("selected"):
                selection = dict(selection)
                selection.setdefault("offered", list(allowed_tools or []))
                selection.setdefault("narrowed",
                                     len(selection["selected"]) < len(allowed_tools or []))
                selection.setdefault("fallback", False)
                selection.setdefault("scores", {})
                self.last_selection = selection
                return selection
            # An injected selector that returns nothing usable falls
            # back to the whole allowed list (fail-open, as with an
            # embedding failure) — selection never gates the turn.
            selection = {"selected": list(allowed_tools or []), "scores": {},
                         "narrowed": False, "fallback": True,
                         "offered": list(allowed_tools or [])}
            self.last_selection = selection
            return selection
        selection = select_tools(query, candidates, max_tools=max_tools)
        self.last_selection = selection
        return selection

    def begin_turn(self, allowed_tools: list[str],
                   *, selected: list[str] | None = None) -> TurnContract:
        """Freeze the turn contract from the allowed list + registry.

        ``offered`` is the allowed list intersected with the registry
        (a tool the loop allows but the registry does not have is not
        offered — it is refused at call time, never silently run);
        ``executable`` is the same set, so the TurnContract invariant
        (required ⊆ offered ⊆ executable) holds by construction.
        The frozen schemas are plain copies, so later registry
        changes cannot widen the turn.

        P3-34: ``selected`` (from :meth:`select_for_turn`) narrows
        the offered set further — ``offered = selected ∩ allowed ∩
        registered``. The contract still enforces the ceiling: a
        selected tool outside the allowed list or the registry is
        never offered.
        """
        allowed = list(allowed_tools or [])
        if selected is not None:
            allowed = [t for t in selected if t in allowed]
        offered = [t for t in allowed if self.registry.has(t)]
        dropped = sorted(set(allowed_tools or []) - set(offered))
        if dropped:
            logger.debug("loop core: %d allowed tool(s) not in registry: %s",
                         len(dropped), dropped)
        schemas = {}
        for name in offered:
            entry = self.registry.schema(name)
            if entry is not None:
                schemas[name] = dict(entry.get("function") or {})
        self.contract = TurnContract(
            required=[], offered=list(offered), executable=list(offered),
            tool_schemas=schemas)
        return self.contract

    def check_tool_call(self, name: str) -> tuple[str, str]:
        """Check one tool call against the frozen contract.

        ``("ok", "")`` or the contract's ``("unavailable" | "denied",
        detail)``. Raises ``RuntimeError`` when no turn has begun —
        a call must never be checked against a contract that was
        never frozen.
        """
        if self.contract is None:
            raise RuntimeError(
                "LoopCore.check_tool_call called before begin_turn: "
                "refusing to check a call against an unfrozen contract")
        return self.registry.check(self.contract, name)

    def refusal_for(self, name: str) -> dict | None:
        """The legacy refusal payload for a call, or None when allowed.

        The model-facing message is byte-identical to what the loop
        yielded before the seam existed; only the decision's home
        moved (list test → frozen contract).
        """
        status, _detail = self.check_tool_call(name)
        if status == "ok":
            return None
        return {"error": UNAVAILABLE_DETAIL}

    # --------------------------------------------------------- planning
    def plan_calls(self, calls: list) -> list[list[PlannedCall]]:
        """Order tool calls into parallel groups honouring ``reads``.

        Accepts the loop's raw calls in any of the shapes the
        provider returns — plain dicts, ``PlannedCall`` objects, or
        attribute-style objects (LiteLLM / SimpleNamespace, which is
        what ``run_agent`` actually receives) — and normalises them
        before planning. Ordering-only (D-P321-2): a planning error
        (duplicate id, unknown dependency, cycle) falls back to the
        original order in a single group instead of gating the turn
        — planning must never change what runs. The loop still
        executes the groups sequentially in order; parallel execution
        inside a group is a deliberate leftover (it needs the
        async-approval + journal interaction re-verified).
        """
        planned = self._coerce(calls)
        try:
            return plan_tool_calls(planned)
        except ValueError as exc:
            logger.warning("loop core: tool-call planning failed (%s); "
                           "running calls in original order", exc)
            return [planned]

    @staticmethod
    def _coerce(calls: list) -> list[PlannedCall]:
        """Normalise raw provider calls to PlannedCall objects.

        Dicts carry ``id`` / ``name`` / ``args`` / ``reads``;
        attribute-style calls (LiteLLM) carry the name under
        ``function.name`` and no ``reads``. Arguments are NOT parsed
        here — the loop parses (and strictly validates) them later,
        so a corrupt argument string can never be planned into an
        execution.
        """
        # P17-AUTO-AGENT: planning is ordering-only and must never
        # crash the turn on weak-provider garbage (non-object args,
        # non-list reads, unhashable ids, non-call entries) — coerce
        # each field defensively; the loop's own validation still
        # decides what may execute.
        def _text(value: Any) -> str:
            return value if isinstance(value, str) else (
                str(value) if isinstance(value, (int, float)) else "")

        def _reads(value: Any) -> list[str]:
            if isinstance(value, (list, tuple)):
                return [_text(r) for r in value if _text(r)]
            return []

        out: list[PlannedCall] = []
        for raw in calls or []:
            if isinstance(raw, PlannedCall):
                out.append(raw)
            elif isinstance(raw, dict):
                fn = raw.get("function") or raw.get("function_call") or {}
                if not isinstance(fn, dict):
                    fn = {}
                args = raw.get("args")
                out.append(PlannedCall(
                    id=_text(raw.get("id", "")),
                    name=_text(raw.get("name") or fn.get("name", "")),
                    args=dict(args) if isinstance(args, dict) else {},
                    reads=_reads(raw.get("reads"))))
            else:
                fn = _field(raw, "function", None) or _field(
                    raw, "function_call", None) or {}
                out.append(PlannedCall(
                    id=_text(_field(raw, "id", "")),
                    name=_text(_field(fn, "name", "")
                               or _field(raw, "name", "")),
                    reads=_reads(_field(raw, "reads"))))
        return out

    # ------------------------------------------------------------- misc
    def offered_tools(self) -> list[str]:
        """The frozen turn's offered tools (empty before begin_turn)."""
        if self.contract is None:
            return []
        return list(self.contract.offered)
