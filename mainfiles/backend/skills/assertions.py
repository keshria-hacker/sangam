"""
skills/assertions.py — executable preconditions for learned procedures
(Phase D P3-71, adapted mechanism: a skill declares checks that must
hold BEFORE its procedure runs; the executor refuses the run when one
fails, instead of letting the model improvise around a broken setup).

A skill declares assertions in SKILL.md frontmatter:

    assertions:
      - "param:topic non-empty"
      - "param:depth >= 1"
      - "param:format in [pdf, docx]"
      - "tool:web_search available"

The language is a closed, deterministic DSL — deliberately NOT an
expression evaluator. No ``eval``, no attribute access, no function
calls: an assertion can only inspect the run's validated parameters
and the runtime's tool set. Grammar (one assertion per string):

* ``param:<name> present``    — key exists and is not None
* ``param:<name> non-empty``  — present and not "" / [] / {}
* ``param:<name> <op> <value>`` with op in ==, !=, >=, <=, >, <
  (numeric comparison when both sides parse as numbers, else string
  comparison for ==/!= only; ordering on non-numbers fails closed)
* ``param:<name> in [a, b, c]`` — membership (string form)
* ``tool:<name> available``   — the runtime offers this tool

Invalid syntax is an authoring error: ``parse_assertion`` raises
ValueError, ``run_skill_checks`` reports it, and the executor fails
closed (a skill whose assertions cannot be parsed does not run).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_PARAM_RE = re.compile(
    r"^param:(?P<name>[A-Za-z_][A-Za-z0-9_-]*)\s+(?P<rest>.+)$")
_TOOL_RE = re.compile(
    r"^tool:(?P<name>[A-Za-z0-9_][A-Za-z0-9_.-]*)\s+available$")
_COMPARE_RE = re.compile(r"^(==|!=|>=|<=|>|<)\s+(.+)$")
_IN_RE = re.compile(r"^in\s+\[(.*)\]$")


@dataclass(frozen=True)
class Assertion:
    """One parsed assertion. ``raw`` is the declared string."""

    raw: str
    kind: str  # "present" | "non-empty" | "compare" | "in" | "tool"
    name: str
    op: str = ""
    value: str = ""
    values: tuple[str, ...] = ()


def parse_assertion(raw: Any) -> Assertion:
    """Parse one declared assertion; ValueError on invalid syntax."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"assertion must be a non-empty string: {raw!r}")
    text = raw.strip()
    tool = _TOOL_RE.match(text)
    if tool:
        return Assertion(raw=text, kind="tool", name=tool.group("name"))
    param = _PARAM_RE.match(text)
    if not param:
        raise ValueError(
            f"invalid assertion {text!r}: expected 'param:<name> ...' "
            "or 'tool:<name> available'")
    name, rest = param.group("name"), param.group("rest").strip()
    if rest in ("present", "non-empty"):
        return Assertion(raw=text, kind=rest, name=name)
    in_match = _IN_RE.match(rest)
    if in_match:
        values = tuple(v.strip().strip("'\"")
                       for v in in_match.group(1).split(",") if v.strip())
        if not values:
            raise ValueError(f"invalid assertion {text!r}: empty 'in' list")
        return Assertion(raw=text, kind="in", name=name, values=values)
    compare = _COMPARE_RE.match(rest)
    if compare:
        value = compare.group(2).strip().strip("'\"")
        if not value:
            raise ValueError(f"invalid assertion {text!r}: missing value")
        return Assertion(raw=text, kind="compare", name=name,
                         op=compare.group(1), value=value)
    raise ValueError(
        f"invalid assertion {text!r}: expected present, non-empty, "
        "a comparison (==, !=, >=, <=, >, <), or 'in [...]'")


def parse_assertions(declared: Any) -> list[Assertion]:
    """Parse a frontmatter ``assertions`` value (must be a list)."""
    if declared is None:
        return []
    if not isinstance(declared, list):
        raise ValueError("assertions must be a list of strings")  # noqa: TRY004 — authoring errors are ValueError by contract
    return [parse_assertion(item) for item in declared]


def _as_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _check_one(assertion: Assertion, params: dict[str, Any],
               available_tools: set[str] | None) -> tuple[bool, str]:
    if assertion.kind == "tool":
        if available_tools is None:
            # No narrowed runtime supplied: the full universe decides,
            # same rule as check_runtime_tools (SG-0102).
            from .registry import default_runtime_tools  # noqa: PLC0415 — lazy: avoids import cycle / keeps module light

            available_tools = default_runtime_tools()
        ok = assertion.name in available_tools
        return ok, ("" if ok else
                    f"tool {assertion.name!r} is not available in this runtime")
    present = assertion.name in params and params[assertion.name] is not None
    if assertion.kind == "present":
        return present, ("" if present else
                         f"parameter {assertion.name!r} is missing")
    if not present:
        return False, f"parameter {assertion.name!r} is missing"
    value = params[assertion.name]
    if assertion.kind == "non-empty":
        ok = value not in ("", [], {})
        return ok, ("" if ok else
                    f"parameter {assertion.name!r} is empty")
    if assertion.kind == "in":
        ok = str(value) in assertion.values
        return ok, ("" if ok else
                    f"parameter {assertion.name!r}={value!r} is not one of "
                    f"{list(assertion.values)}")
    # compare
    left_num, right_num = _as_number(value), _as_number(assertion.value)
    if assertion.op in (">=", "<=", ">", "<"):
        if left_num is None or right_num is None:
            return False, (f"parameter {assertion.name!r}={value!r} cannot "
                           f"be ordered against {assertion.value!r}")
        ok = {">=": left_num >= right_num, "<=": left_num <= right_num,
              ">": left_num > right_num, "<": left_num < right_num}[assertion.op]
    elif left_num is not None and right_num is not None:
        ok = (left_num == right_num) if assertion.op == "==" \
            else (left_num != right_num)
    else:
        ok = (str(value) == assertion.value) if assertion.op == "==" \
            else (str(value) != assertion.value)
    return ok, ("" if ok else
                f"parameter {assertion.name!r}={value!r} does not satisfy "
                f"{assertion.op} {assertion.value!r}")


def check_assertions(declared: Any, params: dict[str, Any] | None,
                     available_tools: Any | None = None) -> dict:
    """Evaluate declared assertions against one run's inputs.

    Returns {ok, results: [{assertion, passed, reason}], failed: [...]}.
    A declaration that does not parse fails closed: ok=False with the
    parse error as the reason — an unparseable guard is no guard.
    """
    try:
        assertions = parse_assertions(declared)
    except ValueError as exc:
        return {"ok": False,
                "results": [{"assertion": str(declared), "passed": False,
                             "reason": f"invalid assertion declaration: {exc}"}],
                "failed": [str(declared)]}
    tools = None if available_tools is None else {str(t) for t in available_tools}
    results = []
    for assertion in assertions:
        passed, reason = _check_one(assertion, params or {}, tools)
        results.append({"assertion": assertion.raw,
                        "passed": passed, "reason": reason})
    failed = [r["assertion"] for r in results if not r["passed"]]
    return {"ok": not failed, "results": results, "failed": failed}
