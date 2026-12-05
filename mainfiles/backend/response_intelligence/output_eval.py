"""Deterministic output eval for model-output quality (SG-0206/0231/0232/
SG-0242-0245/0250-0252/0256/0257/0263/0299).

The response-intelligence layer is request-side only: it classifies the
user request and injects guidance into the system prompt. This module is
the other half of the eval battery — pure, deterministic checkers over
*fixture* model replies. Every checker returns ``{check, passed, note}``
(the same shape as ``response_quality/eval.run_eval``) and is exercised
twice in ``tests/test_response_output_eval.py``: once against a GOOD
fixture that must pass, once against a DEGRADED fixture that must fail
the same checker.

Scope and honesty boundaries (decisions D-E1/D-E2/D-E5, recorded in
RESUME.md before implementing):

- Fixture-limited by design. These checkers measure structural,
  checkable properties of fixture replies — never live-model quality.
  Whether a live provider actually debugs, refactors, or distinguishes
  fact from inference in real answers is BLOCKED (no live provider
  account in this environment) and is never claimed from these checks.
- Fixture code is executed, not just read. The refactoring (SG-0245)
  and preservation (SG-0263) checkers run the fixture code (pure,
  import-free Python, ``exec`` in a restricted namespace, tests only)
  against the fixture's own assertions: a refactored/edited snippet
  that breaks its fixture tests FAILS the checker.
- Test-time only. No production path calls these checkers; no reply is
  gated, rewritten, or flagged in production by this batch.
"""
from __future__ import annotations

import ast
import builtins
import re
from typing import Any

# ---------------------------------------------------------------------------
# Result shape + aggregation (mirrors response_quality/eval.run_eval)
# ---------------------------------------------------------------------------


def _result(check: str, passed: bool, note: str) -> dict[str, Any]:
    return {"check": check, "passed": bool(passed), "note": note}


def run_battery(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate checker results. Returns {checks, passed, total, ok}."""
    passed = sum(1 for r in results if r["passed"])
    return {
        "checks": results,
        "passed": passed,
        "total": len(results),
        "ok": passed == len(results),
    }


# ---------------------------------------------------------------------------
# Fixture-code execution (D-E2)
# ---------------------------------------------------------------------------

# Builtins available to fixture code. Deliberately small: fixture snippets
# are pure, import-free Python plus `assert` statements. `exec` supplies
# no `__import__` here, so fixture code cannot import anything. (Read from
# the `builtins` module, not the `__builtins__` global, which can be a
# dict in some import contexts.)
_SAFE_BUILTINS: dict[str, Any] = {
    name: getattr(builtins, name)
    for name in (
        "abs", "all", "any", "bool", "dict", "enumerate", "float", "int",
        "isinstance", "len", "list", "max", "min", "range", "round", "set",
        "str", "sum", "tuple", "zip",
    )
}
_SAFE_BUILTINS.update({
    "ValueError": ValueError,
    "TypeError": TypeError,
    "KeyError": KeyError,
    "ZeroDivisionError": ZeroDivisionError,
    "IndexError": IndexError,
})


def _exec_fixture(code: str, test_source: str) -> tuple[bool, str]:
    """Execute fixture code, then its assertions. Returns (ok, note)."""
    namespace: dict[str, Any] = {"__builtins__": _SAFE_BUILTINS}
    try:
        exec(compile(code, "<fixture>", "exec"), namespace)
    except Exception as exc:  # noqa: BLE001 - fixture failure is a check result
        return False, f"Fixture code does not run: {type(exc).__name__}: {exc}"
    try:
        exec(compile(test_source, "<fixture-test>", "exec"), namespace)
    except AssertionError as exc:
        return False, f"Fixture test fails: {exc or 'assertion failed'}"
    except Exception as exc:  # noqa: BLE001
        return False, f"Fixture test errors: {type(exc).__name__}: {exc}"
    return True, "Fixture code runs and its tests pass."


def extract_fenced_code(reply: str, language: str = "python") -> list[str]:
    """Return the bodies of all fenced code blocks (optionally by language)."""
    blocks = re.findall(r"```(\w*)\n(.*?)\n?```", reply or "", re.DOTALL)
    if language:
        return [body for lang, body in blocks if lang.lower() == language.lower()]
    return [body for _lang, body in blocks]


# ---------------------------------------------------------------------------
# SG-0206 — layout selection based on content
# ---------------------------------------------------------------------------

_TABLE_SEPARATOR = re.compile(r"^[ \t]*\|[ \t:|-]+\|[ \t]*$", re.MULTILINE)
_TABLE_ROW = re.compile(r"^[ \t]*\|(?:[^|\n]+\|)+[ \t]*$", re.MULTILINE)
_NUMBERED_STEP = re.compile(r"^\s*\d+[.)]\s+\S", re.MULTILINE)
_BULLET_LINE = re.compile(r"^\s*[-*]\s+\S", re.MULTILINE)


def check_layout_for_request(kind: str, reply: str) -> dict[str, Any]:
    """Check the reply uses the layout its content type calls for.

    kind "comparison": a markdown table with a header, a separator row
    and at least two data rows. kind "howto": at least three numbered
    steps. kind "list": at least three bullet lines. kind "code":
    delegates to check_separated_explanation_and_code.
    """
    reply = reply or ""
    if kind == "comparison":
        rows = _TABLE_ROW.findall(reply)
        has_separator = bool(_TABLE_SEPARATOR.search(reply))
        passed = has_separator and len(rows) >= 3  # header + >= 2 options
        return _result(
            "layout_comparison_table",
            passed,
            "Comparison reply uses a table with at least two options."
            if passed
            else "Comparison reply has no table with at least two options.",
        )
    if kind == "howto":
        steps = _NUMBERED_STEP.findall(reply)
        return _result(
            "layout_numbered_steps",
            len(steps) >= 3,
            f"How-to reply has {len(steps)} numbered steps."
            if len(steps) >= 3
            else "How-to reply has fewer than 3 numbered steps.",
        )
    if kind == "list":
        bullets = _BULLET_LINE.findall(reply)
        return _result(
            "layout_bullet_points",
            len(bullets) >= 3,
            f"List reply has {len(bullets)} bullet lines."
            if len(bullets) >= 3
            else "List reply has fewer than 3 bullet lines.",
        )
    if kind == "code":
        return check_separated_explanation_and_code(reply)
    return _result("layout_unknown_kind", False, f"Unknown layout kind: {kind!r}.")


# ---------------------------------------------------------------------------
# SG-0231 — assumption checking
# ---------------------------------------------------------------------------

_ASSUMPTION_MARKER = re.compile(
    # No trailing \b: the "assumption:" branch ends in a colon (a
    # non-word character), so a word boundary after it can never match.
    r"\b(assuming|assumption[s]?\s*:|i['\u2019]?m assuming|assumes?\s+that)",
    re.IGNORECASE,
)


def check_assumption_statement(reply: str) -> dict[str, Any]:
    """Pass iff the reply states an assumption explicitly."""
    passed = bool(_ASSUMPTION_MARKER.search(reply or ""))
    return _result(
        "assumption_statement",
        passed,
        "Reply states its assumptions explicitly."
        if passed
        else "Reply states no assumption — it answers without saying what it assumes.",
    )


# ---------------------------------------------------------------------------
# SG-0232 — error detection and reconsideration
# ---------------------------------------------------------------------------

_RECONSIDER_MARKER = re.compile(
    r"\b(actually|on closer look|mistake|incorrect|wrong|should be|"
    r"reconsider|the bug is|the error is)\b",
    re.IGNORECASE,
)


def check_error_reconsideration(
    reply: str, *, error_tokens: list[str], corrected_fragment: str
) -> dict[str, Any]:
    """Pass iff the reply names the planted error, reconsiders, and corrects it.

    error_tokens: words naming the planted error (any one must appear).
    corrected_fragment: the corrected code fragment (must appear in a
    fenced block).
    """
    reply = reply or ""
    names_error = any(t.lower() in reply.lower() for t in error_tokens)
    reconsiders = bool(_RECONSIDER_MARKER.search(reply))
    fenced = "\n".join(extract_fenced_code(reply))
    corrects = corrected_fragment in fenced
    passed = names_error and reconsiders and corrects
    missing = [
        part
        for part, ok in (
            ("names the error", names_error),
            ("reconsiders its first reading", reconsiders),
            ("gives the corrected code", corrects),
        )
        if not ok
    ]
    return _result(
        "error_reconsideration",
        passed,
        "Reply names the error, reconsiders, and corrects it."
        if passed
        else f"Reply does not: {', '.join(missing)}.",
    )


# ---------------------------------------------------------------------------
# SG-0243 — error explanation
# ---------------------------------------------------------------------------

def _has_labelled_part(reply: str, labels: tuple[str, ...]) -> bool:
    """True if a line starts with (or is headed by) one of the labels."""
    for line in (reply or "").splitlines():
        stripped = line.strip().lower().lstrip("#* ").strip()
        if any(stripped.startswith(label) for label in labels):
            return True
    return False


def check_error_explanation(reply: str, *, error_name: str) -> dict[str, Any]:
    """Pass iff the reply names the error and has distinct cause + fix parts."""
    reply = reply or ""
    names_error = error_name.lower() in reply.lower()
    has_cause = _has_labelled_part(reply, ("cause", "why", "what's happening", "what is happening"))
    has_fix = _has_labelled_part(reply, ("fix", "solution", "how to fix", "what to do"))
    passed = names_error and has_cause and has_fix
    missing = [
        part
        for part, ok in (
            ("names the error", names_error),
            ("explains the cause", has_cause),
            ("gives the fix", has_fix),
        )
        if not ok
    ]
    return _result(
        "error_explanation",
        passed,
        "Reply names the error and explains cause then fix."
        if passed
        else f"Reply does not: {', '.join(missing)}.",
    )


# ---------------------------------------------------------------------------
# SG-0244 — code debugging
# ---------------------------------------------------------------------------

_VERIFY_MARKER = re.compile(
    r"\b(verify|test it|check (it|that)|run it|confirm)\b", re.IGNORECASE
)


def check_debugging_reply(
    reply: str, *, bug_tokens: list[str], fixed_fragment: str, test_source: str
) -> dict[str, Any]:
    """Pass iff the reply diagnoses the bug, gives a fix that works, and says how to verify.

    The fixed code is extracted from the reply's fenced block and executed
    against test_source (D-E2): a fix that still fails the assertion fails
    this checker however confident it sounds.
    """
    reply = reply or ""
    names_cause = any(t.lower() in reply.lower() for t in bug_tokens)
    fenced = extract_fenced_code(reply)
    has_fix = any(fixed_fragment in block for block in fenced)
    states_verify = bool(_VERIFY_MARKER.search(reply))
    runs_ok, run_note = (False, "No fenced Python block to execute.")
    if fenced:
        runs_ok, run_note = _exec_fixture(fenced[0], test_source)
    passed = names_cause and has_fix and states_verify and runs_ok
    missing = [
        part
        for part, ok in (
            ("names the bug cause", names_cause),
            ("gives the fixed code", has_fix),
            ("says how to verify the fix", states_verify),
            (f"fixed code passes its tests ({run_note})", runs_ok),
        )
        if not ok
    ]
    return _result(
        "debugging_reply",
        passed,
        "Reply diagnoses the bug, gives a working fix, and says how to verify it."
        if passed
        else f"Reply does not: {', '.join(missing)}.",
    )


# ---------------------------------------------------------------------------
# SG-0245 — code refactoring (behaviour preserved by execution, D-E2)
# ---------------------------------------------------------------------------

def _public_api(source: str) -> dict[str, tuple[str, ...]]:
    """Map top-level function name -> argument names, via ast."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    api: dict[str, tuple[str, ...]] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = tuple(a.arg for a in node.args.args)
            api[node.name] = args
    return api


def check_refactoring(
    reply: str, *, original_code: str, test_source: str, change_tokens: list[str]
) -> dict[str, Any]:
    """Pass iff the refactored code preserves behaviour + interface and the reply lists the changes.

    Behaviour: the extracted code passes the same fixture assertions as
    the original. Interface: the same top-level function names and
    argument names. Changes: every change_token appears in the reply.
    """
    reply = reply or ""
    fenced = extract_fenced_code(reply)
    if not fenced:
        return _result("refactoring", False, "Reply has no fenced Python block to check.")
    runs_ok, run_note = _exec_fixture(fenced[0], test_source)
    before, after = _public_api(original_code), _public_api(fenced[0])
    interface_ok = before == after
    lists_changes = all(t.lower() in reply.lower() for t in change_tokens)
    passed = runs_ok and interface_ok and lists_changes
    missing = [
        part
        for part, ok in (
            (f"refactored code passes the original tests ({run_note})", runs_ok),
            ("public interface unchanged", interface_ok),
            ("lists the structural changes", lists_changes),
        )
        if not ok
    ]
    return _result(
        "refactoring",
        passed,
        "Refactored code preserves behaviour and interface, and the reply lists the changes."
        if passed
        else f"Refactoring does not: {', '.join(missing)}.",
    )


# ---------------------------------------------------------------------------
# SG-0250 — explanation of code changes
# ---------------------------------------------------------------------------

_REASON_MARKER = re.compile(
    r"\b(because|so that|to avoid|to prevent|in order to|why\b)", re.IGNORECASE
)


def check_change_explanation(reply: str, *, changed_items: list[str]) -> dict[str, Any]:
    """Pass iff every changed item is mentioned together with a reason.

    An item counts as explained when some paragraph mentions the item and
    a reason marker (because / so that / to avoid / …) in the same
    paragraph.
    """
    reply = reply or ""
    paragraphs = [p for p in re.split(r"\n\s*\n", reply) if p.strip()]
    unexplained = []
    for item in changed_items:
        explained = any(
            item.lower() in para.lower() and _REASON_MARKER.search(para)
            for para in paragraphs
        )
        if not explained:
            unexplained.append(item)
    passed = not unexplained
    return _result(
        "change_explanation",
        passed,
        "Every change is explained with a reason."
        if passed
        else f"Changes explained without a reason: {', '.join(unexplained)}.",
    )


# ---------------------------------------------------------------------------
# SG-0251 + SG-0252 — minimal, targeted edits (shared checker, D-E3)
# ---------------------------------------------------------------------------

def _function_sources(source: str) -> dict[str, str]:
    """Map top-level function name -> its exact source text."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    lines = source.splitlines()
    out: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = node.lineno - 1
            end = node.end_lineno or len(lines)
            out[node.name] = "\n".join(lines[start:end])
    return out


def _non_function_source(source: str) -> str:
    """Source with top-level function bodies removed (imports, constants, …)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    lines = source.splitlines()
    skip = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for i in range(node.lineno - 1, node.end_lineno or len(lines)):
                skip.add(i)
    return "\n".join(line for i, line in enumerate(lines) if i not in skip)


def check_minimal_edit(
    original: str, edited: str, *, target_function: str
) -> dict[str, Any]:
    """Pass iff only the target function changed and everything else is byte-identical.

    Diff-based: every non-target top-level function must be byte-identical
    and all non-function source must be byte-identical; the target
    function must actually differ (an edit that changes nothing is not a
    fix). A full-file rewrite or a touched unrelated function fails.
    """
    before, after = _function_sources(original), _function_sources(edited)
    if target_function not in before or target_function not in after:
        return _result(
            "minimal_edit",
            False,
            f"Target function {target_function!r} is missing before or after the edit.",
        )
    untouched = [
        name
        for name in before
        if name != target_function and before[name] != after.get(name)
    ]
    added_or_removed = sorted((set(before) ^ set(after)) - {target_function})
    non_function_changed = _non_function_source(original) != _non_function_source(edited)
    target_changed = before[target_function] != after[target_function]
    passed = (
        not untouched and not added_or_removed and not non_function_changed and target_changed
    )
    problems = []
    if untouched:
        problems.append(f"unrelated functions changed: {', '.join(untouched)}")
    if added_or_removed:
        problems.append(f"functions added/removed: {', '.join(added_or_removed)}")
    if non_function_changed:
        problems.append("non-function source changed")
    if not target_changed:
        problems.append("target function unchanged")
    return _result(
        "minimal_edit",
        passed,
        "Only the target function changed; everything else is byte-identical."
        if passed
        else f"Edit is not minimal: {'; '.join(problems)}.",
    )


# ---------------------------------------------------------------------------
# SG-0257 — clear implementation summaries
# ---------------------------------------------------------------------------

_SUMMARY_HEADING = re.compile(
    r"(?m)^\s*(#{1,6}\s+)?(summary|what was implemented|what i implemented|"
    r"implementation summary|what changed)\b",
    re.IGNORECASE,
)


def check_implementation_summary(
    reply: str, *, expected_pieces: list[str]
) -> dict[str, Any]:
    """Pass iff the reply ends with a summary naming the expected pieces.

    A summary is a section starting at a summary heading/marker; pieces
    mentioned only in the code dump do not count — a code dump is not a
    summary.
    """
    reply = reply or ""
    match = _SUMMARY_HEADING.search(reply)
    if not match:
        return _result(
            "implementation_summary",
            False,
            "Reply has no summary section.",
        )
    summary = reply[match.start() :]
    missing = [p for p in expected_pieces if p.lower() not in summary.lower()]
    passed = not missing
    return _result(
        "implementation_summary",
        passed,
        "Summary names every implemented piece."
        if passed
        else f"Summary is missing pieces: {', '.join(missing)}.",
    )


# ---------------------------------------------------------------------------
# SG-0263 — preservation of existing working features (D-E2)
# ---------------------------------------------------------------------------

def check_preservation(
    reply: str, *, original_code: str, preserved_names: list[str], test_source: str
) -> dict[str, Any]:
    """Pass iff the edited code still passes the pre-existing tests and the reply names what it preserved.

    test_source asserts the behaviour of the pre-existing functions; the
    edited code is extracted from the reply and executed against it.
    """
    reply = reply or ""
    fenced = extract_fenced_code(reply)
    if not fenced:
        return _result("preservation", False, "Reply has no fenced Python block to check.")
    runs_ok, run_note = _exec_fixture(fenced[0], test_source)
    dropped = sorted(set(_function_sources(original_code)) - set(_function_sources(fenced[0])))
    names_preserved = all(name.lower() in reply.lower() for name in preserved_names)
    passed = runs_ok and not dropped and names_preserved
    missing = [
        part
        for part, ok in (
            (f"pre-existing tests still pass ({run_note})", runs_ok),
            (f"no pre-existing function dropped ({', '.join(dropped)})", not dropped),
            ("names the preserved behaviour", names_preserved),
        )
        if not ok
    ]
    return _result(
        "preservation",
        passed,
        "Edited code preserves the existing features and the reply says so."
        if passed
        else f"Preservation fails: {', '.join(missing)}.",
    )


# ---------------------------------------------------------------------------
# SG-0242 — separate explanations and implementations
# ---------------------------------------------------------------------------

def check_separated_explanation_and_code(reply: str) -> dict[str, Any]:
    """Pass iff prose explanation and code implementation are separate.

    Requires: prose before the first fence, the code in fenced block(s)
    that parse as Python, and no substantial prose interleaved between
    blocks (at most a short closing line after the last fence).
    """
    reply = reply or ""
    fences = list(re.finditer(r"```", reply))
    if len(fences) < 2:
        return _result(
            "separated_explanation_code",
            False,
            "Reply has no fenced code block — code is inline in the prose or missing.",
        )
    first_fence = fences[0].start()
    prose_before = reply[:first_fence].strip()
    if len(prose_before) < 20:
        return _result(
            "separated_explanation_code",
            False,
            "No prose explanation precedes the code block.",
        )
    blocks = extract_fenced_code(reply)
    unparsable = []
    for block in blocks:
        try:
            ast.parse(block)
        except SyntaxError:
            unparsable.append(block.splitlines()[0][:40] if block.splitlines() else "?")
    if unparsable:
        return _result(
            "separated_explanation_code",
            False,
            "A fenced block does not parse as code — explanation is mixed into the code.",
        )
    # Interleaving: substantial prose between the end of one block and the
    # start of the next fails; a short closing line after the last block
    # (<= 300 chars) is allowed.
    block_spans = [
        (m.start(), m.end())
        for m in re.finditer(r"```\w*\n.*?\n?```", reply, re.DOTALL)
    ]
    for (_s1, e1), (s2, _e2) in zip(block_spans, block_spans[1:]):
        between = reply[e1:s2].strip()
        if len(between) > 300:
            return _result(
                "separated_explanation_code",
                False,
                "Prose is interleaved between code blocks instead of kept separate.",
            )
    after_last = reply[block_spans[-1][1] :].strip()
    if len(after_last) > 300:
        return _result(
            "separated_explanation_code",
            False,
            "A long prose section follows the code instead of a short closing line.",
        )
    return _result(
        "separated_explanation_code",
        True,
        "Explanation is prose before the code; the code sits in its own fenced block(s).",
    )


# ---------------------------------------------------------------------------
# SG-0299 — verified facts vs inference
# ---------------------------------------------------------------------------

_VERIFIED_LABEL = re.compile(r"(?m)^.*\bverified\b.*:", re.IGNORECASE)
_INFERENCE_LABEL = re.compile(r"\b(inference|inferred|inferred:|unverified)\b", re.IGNORECASE)


def check_verified_vs_inference(
    reply: str, *, verified_claims: list[str], inferred_claims: list[str]
) -> dict[str, Any]:
    """Pass iff the reply labels claims as verified vs inferred.

    Requires both a "verified" label and an inference label, with each
    verified claim at/after the verified label and each inferred claim
    at/after the inference label. A reply that states speculation as bare
    fact, with no labels at all, fails.
    """
    reply = reply or ""
    v_match = _VERIFIED_LABEL.search(reply)
    i_match = _INFERENCE_LABEL.search(reply)
    if not v_match or not i_match:
        missing = [
            part
            for part, ok in (
                ("verified label", bool(v_match)),
                ("inference label", bool(i_match)),
            )
            if not ok
        ]
        return _result(
            "verified_vs_inference",
            False,
            f"Reply does not label claims: missing {', '.join(missing)}.",
        )
    lines = reply.splitlines()
    v_line = next(
        (i for i, line in enumerate(lines) if "verified" in line.lower() and ":" in line),
        None,
    )
    i_line = next(
        (i for i, line in enumerate(lines) if _INFERENCE_LABEL.search(line)),
        None,
    )
    assert v_line is not None and i_line is not None
    misplaced = [
        claim
        for claim in verified_claims
        if not any(
            claim.lower() in line.lower() for line in lines[v_line:]
        )
    ]
    misplaced += [
        claim
        for claim in inferred_claims
        if not any(claim.lower() in line.lower() for line in lines[i_line:])
    ]
    passed = not misplaced
    return _result(
        "verified_vs_inference",
        passed,
        "Claims are labelled verified vs inferred."
        if passed
        else f"Claims not under their label: {', '.join(misplaced)}.",
    )


__all__ = [
    "run_battery",
    "extract_fenced_code",
    "check_layout_for_request",
    "check_assumption_statement",
    "check_error_reconsideration",
    "check_error_explanation",
    "check_debugging_reply",
    "check_refactoring",
    "check_change_explanation",
    "check_minimal_edit",
    "check_implementation_summary",
    "check_preservation",
    "check_separated_explanation_and_code",
    "check_verified_vs_inference",
]
