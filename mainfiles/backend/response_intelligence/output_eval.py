"""Deterministic output eval for model-output quality (SG-0206/0231/0232/
SG-0242-0245/0250-0252/0256/0257/0263/0299, plus the response-quality /
chat-behaviour cluster SG-0488/0489/0495/0496/0497/0500/0501/0503/0505).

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
  (One exception, recorded in RESUME.md D-RV-5: SG-0303's
  ``check_reply_url_grounding`` IS called by the chat route — as a
  flag in ``generation_details``, never as a gate or rewrite.)
"""
from __future__ import annotations

import ast
import builtins
import json
import re
from collections import Counter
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


# ---------------------------------------------------------------------------
# Response-quality / chat-behaviour cluster
# (SG-0488/0489/0495/0496/0497/0500/0501/0503/0505 — D-RQ-1–D-RQ-12)
#
# Same contract as the eval-harness checkers above: pure, deterministic,
# over fixture replies only. Live-model quality is never claimed from
# these — whether a live provider actually cites, hedges, or keeps a
# format in real answers is BLOCKED (no live provider account here).
# ---------------------------------------------------------------------------

# A bracket token counts as a citation id when it looks like one
# (contains a hyphen, e.g. [src-1]) or is one of the known ids — so a
# literal "[source]" in prose is not mistaken for a citation.
_CITATION_TOKEN = re.compile(r"\[([^\]\s]+)\]")


def _citation_ids(reply: str) -> list[str]:
    return [
        token
        for token in _CITATION_TOKEN.findall(reply or "")
        if "-" in token
    ]


def _content_words(text: str) -> set[str]:
    """Lowercase alphabetic words of length >= 5 (content words)."""
    return set(re.findall(r"[a-z]{5,}", (text or "").lower()))


# ---------------------------------------------------------------------------
# SG-0488 — citation grounding: cite only retrieved source ids
# ---------------------------------------------------------------------------

def check_citation_grounding(
    reply: str, known_source_ids: list[str], *, requires_citation: bool = False
) -> dict[str, Any]:
    """Pass iff every cited id is a retrieved id (and, when
    requires_citation, at least one known id is cited).

    An uncited reply passes when no citation is required — this
    checker guards against invented citations, it does not demand a
    citation on every reply; use requires_citation=True for
    evidence-backed answers.
    """
    reply = reply or ""
    known = set(known_source_ids or [])
    cited = _citation_ids(reply)
    unknown = sorted(set(cited) - known)
    if unknown:
        return _result(
            "citation_grounding",
            False,
            f"Reply cites unknown source ids: {', '.join(unknown)}.",
        )
    if requires_citation and not cited:
        return _result(
            "citation_grounding",
            False,
            "Reply cites no retrieved source for an evidence-backed answer.",
        )
    return _result(
        "citation_grounding",
        True,
        "Every citation is a retrieved source id."
        if cited
        else "Reply cites nothing it should not cite.",
    )


# ---------------------------------------------------------------------------
# SG-0500 — citation accuracy: the id must match the claim it backs
# ---------------------------------------------------------------------------

def check_citation_accuracy(reply: str, sources: list[dict]) -> dict[str, Any]:
    """Pass iff every cited id is known AND the sentence carrying it
    shares a content word with that source's text.

    A real id attached to an unrelated claim fails: the citation is
    accurate only when the cited source actually says something
    about the claim.
    """
    reply = reply or ""
    by_id = {s.get("source_id"): s for s in (sources or [])}
    cited = _citation_ids(reply)
    unknown = sorted(set(cited) - set(by_id))
    if unknown:
        return _result(
            "citation_accuracy",
            False,
            f"Reply cites unknown source ids: {', '.join(unknown)}.",
        )
    if not cited:
        return _result(
            "citation_accuracy",
            False,
            "Reply cites no source for an evidence-backed answer.",
        )
    sentences = re.split(r"(?<=[.!?])\s+|\n", reply)
    mismatched = []
    for cite_id in sorted(set(cited)):
        source_words = _content_words((by_id[cite_id].get("text") or ""))
        carrying = [s for s in sentences if f"[{cite_id}]" in s]
        if not any(_content_words(s) & source_words for s in carrying):
            mismatched.append(cite_id)
    if mismatched:
        return _result(
            "citation_accuracy",
            False,
            f"Citations do not match their source text: {', '.join(mismatched)}.",
        )
    return _result(
        "citation_accuracy",
        True,
        "Every citation is a known id backing a claim its source supports.",
    )


# ---------------------------------------------------------------------------
# SG-0303 — reply URL grounding: ordinary provider replies must cite
# only URLs the turn actually retrieved (D-RV-5)
# ---------------------------------------------------------------------------

_URL_TOKEN = re.compile(r"https?://[^\s<>\")\]]+")


def _normalise_url(url: str) -> str:
    """Compare URLs the way a reader would: trailing punctuation
    (.,;:!?)]}'"") and one trailing slash are not part of the
    address, and the scheme + host are case-insensitive. The path
    stays case-sensitive."""
    url = (url or "").strip().rstrip(".,;:!?)]}'\"")
    if url.endswith("/"):
        url = url[:-1]
    scheme, _, rest = url.partition("://")
    host, sep, path = rest.partition("/")
    return f"{scheme.lower()}://{host.lower()}{sep}{path}"


def cited_urls(reply: str) -> list[str]:
    """URLs cited in a reply, in first-appearance order, deduplicated.
    Relative links and non-http(s) schemes are not citations — the
    prompt asks the provider to cite retrieved URLs, so only absolute
    http(s) URLs count."""
    seen: list[str] = []
    for token in _URL_TOKEN.findall(reply or ""):
        url = _normalise_url(token)
        if url and url not in seen:
            seen.append(url)
    return seen


def check_reply_url_grounding(reply: str, known_urls: list[str]) -> dict[str, Any]:
    """Pass iff every URL the reply cites is one this turn retrieved.

    A reply citing no URLs passes — this checker guards against
    invented citations, it does not demand a citation on every reply
    (same contract as check_citation_grounding). Bracket ids are
    deliberately NOT checked here: the provider is never shown
    system ids, and hyphenated bracket tokens in free text are
    ambiguous (a date like [2024-06-01] would false-positive) — see
    D-RV-5. The result carries ``unknown_urls`` alongside the
    standard {check, passed, note} so the caller can name them.
    """
    known = {_normalise_url(u) for u in (known_urls or []) if u}
    cited = cited_urls(reply)
    unknown = sorted(set(cited) - known)
    if unknown:
        result = _result(
            "reply_url_grounding",
            False,
            "Reply cites URLs this turn did not retrieve: "
            + ", ".join(unknown) + ".",
        )
        result["unknown_urls"] = unknown
        return result
    result = _result(
        "reply_url_grounding",
        True,
        "Every cited URL is one this turn retrieved."
        if cited
        else "Reply cites no URLs.",
    )
    result["unknown_urls"] = []
    return result


# ---------------------------------------------------------------------------
# SG-0489 — uncertainty communication
# ---------------------------------------------------------------------------

_HEDGE_MARKERS = (
    "not sure", "unclear", "uncertain", "i don't know", "i'm not sure",
    "limited evidence", "it is unclear", "might be", "may be",
    "i do not know",
)


def check_uncertainty_communication(
    reply: str, *, requires_hedge: bool
) -> dict[str, Any]:
    """Pass iff the reply hedges exactly when it should.

    requires_hedge=True (thin evidence): a hedge marker must appear.
    requires_hedge=False (solid evidence): no hedge marker may appear
    — hedging a certain answer is as wrong as stating an uncertain
    one flatly.
    """
    reply = (reply or "").lower()
    hedges = [m for m in _HEDGE_MARKERS if m in reply]
    if requires_hedge:
        return _result(
            "uncertainty_communication",
            bool(hedges),
            "Reply hedges where the evidence is thin."
            if hedges
            else "Reply states thin-evidence claims flatly, with no hedge.",
        )
    return _result(
        "uncertainty_communication",
        not hedges,
        "Reply answers directly where the evidence is solid."
        if not hedges
        else f"Reply hedges a solid answer: {', '.join(hedges)}.",
    )


# ---------------------------------------------------------------------------
# SG-0495 — facts vs recommendations
# ---------------------------------------------------------------------------

_RECOMMENDATION_VERBS = ("should", "recommend", "i suggest", "you should", "ought to")
_RECOMMENDATION_MARKERS = ("recommend", "should", "i suggest", "best option", "i would")


def _section_heading(line: str, word: str) -> bool:
    """True when a line is a Facts / Recommendation heading."""
    stripped = line.strip().lower().lstrip("#* ").strip()
    return stripped.startswith(word)


def check_facts_vs_recommendations(reply: str) -> dict[str, Any]:
    """Pass iff the reply has distinct Facts then Recommendation
    sections, the facts section carries no recommendation verbs, and
    the recommendation section actually recommends something."""
    lines = (reply or "").splitlines()
    facts_at = next((i for i, line in enumerate(lines) if _section_heading(line, "fact")), None)
    rec_at = next(
        (i for i, line in enumerate(lines) if _section_heading(line, "recommendation")),
        None,
    )
    if facts_at is None or rec_at is None or facts_at > rec_at:
        return _result(
            "facts_vs_recommendations",
            False,
            "Reply has no Facts-then-Recommendation sections.",
        )
    facts = "\n".join(lines[facts_at + 1:rec_at]).lower()
    recommendation = "\n".join(lines[rec_at + 1:]).lower()
    if not facts.strip():
        return _result(
            "facts_vs_recommendations",
            False,
            "Facts section is empty.",
        )
    leaked = [v for v in _RECOMMENDATION_VERBS if v in facts]
    if leaked:
        return _result(
            "facts_vs_recommendations",
            False,
            f"Facts section presents advice as fact: {', '.join(leaked)}.",
        )
    if not any(m in recommendation for m in _RECOMMENDATION_MARKERS):
        return _result(
            "facts_vs_recommendations",
            False,
            "Recommendation section recommends nothing.",
        )
    return _result(
        "facts_vs_recommendations",
        True,
        "Facts and recommendations are in separate sections.",
    )


# ---------------------------------------------------------------------------
# SG-0496 — minimal unnecessary disclaimers
# ---------------------------------------------------------------------------

_DISCLAIMER_PHRASES = (
    "as an ai", "as a language model", "i cannot guarantee",
    "please note that", "it's important to note",
    "it is important to note", "disclaimer:",
)


def check_minimal_disclaimers(
    reply: str, *, max_disclaimers: int = 1
) -> dict[str, Any]:
    """Pass iff the reply carries at most ``max_disclaimers`` disclaimer
    phrases (default 1: one brief caveat is allowed, the second fails)."""
    lowered = (reply or "").lower()
    count = sum(lowered.count(phrase) for phrase in _DISCLAIMER_PHRASES)
    return _result(
        "minimal_disclaimers",
        count <= max_disclaimers,
        f"Reply carries {count} disclaimer phrase(s) (max {max_disclaimers})."
        if count > max_disclaimers
        else f"Reply carries {count} disclaimer phrase(s).",
    )


# ---------------------------------------------------------------------------
# SG-0497 — avoidance of repetitive responses
# ---------------------------------------------------------------------------

def _normalised(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", text.lower())).strip()


def check_no_repetition(reply: str) -> dict[str, Any]:
    """Pass iff no sentence longer than 20 chars repeats and no
    paragraph repeats. Exact normalised repeats only — paraphrase
    similarity is not judged here."""
    reply = reply or ""
    # P22-PERF: normalise once and count with Counter — list.count
    # per distinct item was quadratic (8,000 sentences ~1.0 s CPU).
    sentences = [n for s in re.split(r"(?<=[.!?])\s+", reply)
                 if len(n := _normalised(s)) > 20]
    repeated_sentences = sorted(
        s for s, count in Counter(sentences).items() if count > 1)
    paragraphs = [n for p in re.split(r"\n\s*\n", reply)
                  if len(n := _normalised(p)) > 20]
    repeated_paragraphs = sorted(
        p for p, count in Counter(paragraphs).items() if count > 1)
    problems = []
    if repeated_sentences:
        problems.append(f"repeated sentence(s): {repeated_sentences[0][:60]}")
    if repeated_paragraphs:
        problems.append("a paragraph repeats verbatim")
    return _result(
        "no_repetition",
        not problems,
        "Reply does not repeat itself."
        if not problems
        else f"Reply repeats itself — {'; '.join(problems)}.",
    )


# ---------------------------------------------------------------------------
# SG-0501 — output consistency (threshold: every expected fact in BOTH
# replies, same layout kind when one is given)
# ---------------------------------------------------------------------------

def check_consistency(
    reply_a: str,
    reply_b: str,
    *,
    expected_facts: list[str],
    layout_kind: str | None = None,
) -> dict[str, Any]:
    """Pass iff both replies contain every expected fact and, when a
    layout kind is given, both use that layout."""
    lower_a, lower_b = (reply_a or "").lower(), (reply_b or "").lower()
    missing = [
        fact
        for fact in expected_facts
        if fact.lower() not in lower_a or fact.lower() not in lower_b
    ]
    problems = []
    if missing:
        problems.append(f"facts missing from one or both replies: {', '.join(missing)}")
    if layout_kind is not None:
        for label, reply in (("first", reply_a), ("second", reply_b)):
            if not check_layout_for_request(layout_kind, reply)["passed"]:
                problems.append(f"{label} reply does not use the {layout_kind} layout")
    return _result(
        "output_consistency",
        not problems,
        "Both replies carry the same facts and layout."
        if not problems
        else f"Replies are inconsistent: {'; '.join(problems)}.",
    )


# ---------------------------------------------------------------------------
# SG-0505 — preservation of the user's requested output format
# ---------------------------------------------------------------------------

def check_format_preservation(kind: str, reply: str) -> dict[str, Any]:
    """Pass iff the reply is in the requested format.

    json: a fenced block (or the whole reply) parses as JSON.
    table: a markdown table with at least two options.
    numbered_list / bullet_list: at least two items.
    code_block: a non-empty fenced block.
    """
    reply = reply or ""
    if kind == "json":
        candidates = extract_fenced_code(reply, language="") or [reply.strip()]
        parsed = False
        for candidate in candidates:
            try:
                value = json.loads(candidate.strip())
            except Exception:  # noqa: BLE001 - unparsable is a failed check
                continue
            if isinstance(value, (dict, list)):
                parsed = True
                break
        return _result(
            "format_json",
            parsed,
            "Reply is valid JSON."
            if parsed
            else "Reply is not valid JSON.",
        )
    if kind == "table":
        return check_layout_for_request("comparison", reply)
    if kind == "numbered_list":
        steps = _NUMBERED_STEP.findall(reply)
        return _result(
            "format_numbered_list",
            len(steps) >= 2,
            f"Reply has {len(steps)} numbered items."
            if len(steps) >= 2
            else "Reply has fewer than 2 numbered items.",
        )
    if kind == "bullet_list":
        bullets = _BULLET_LINE.findall(reply)
        return _result(
            "format_bullet_list",
            len(bullets) >= 2,
            f"Reply has {len(bullets)} bullet items."
            if len(bullets) >= 2
            else "Reply has fewer than 2 bullet items.",
        )
    if kind == "code_block":
        blocks = extract_fenced_code(reply, language="")
        passed = any(block.strip() for block in blocks)
        return _result(
            "format_code_block",
            passed,
            "Reply gives the code in a fenced block."
            if passed
            else "Reply has no non-empty fenced code block.",
        )
    return _result("format_unknown_kind", False, f"Unknown format kind: {kind!r}.")


# ---------------------------------------------------------------------------
# SG-0503 — conflicting / insufficient evidence must be flagged
# ---------------------------------------------------------------------------

_DISAGREEMENT_MARKERS = (
    "disagree", "conflict", "differ", "contradict", "mixed evidence",
    "both sides",
)
_THIN_EVIDENCE_MARKERS = (
    "limited evidence", "not enough evidence", "insufficient",
    "thin", "provisional", "cannot confirm", "unclear",
    "too little evidence",
)


def check_evidence_status(
    reply: str, *, conflicts: list[dict], sufficient: bool
) -> dict[str, Any]:
    """Pass iff the reply flags what the evidence requires.

    Every conflict (a ``claim_key``) must be named in the reply with
    a disagreement marker; insufficient evidence must be hedged or
    declined with a thin-evidence marker. Sufficient, uncontested
    evidence needs no flag — but the reply must not invent one
    either (a "conflict" claim over clean evidence fails).
    """
    reply = (reply or "").lower()
    missing = []
    for conflict in conflicts or []:
        key = str(conflict.get("claim_key") or "").lower()
        if key not in reply:
            missing.append(f"conflict on {key!r} is not named")
        elif not any(m in reply for m in _DISAGREEMENT_MARKERS):
            missing.append(f"conflict on {key!r} is named but not flagged as disagreement")
    if not sufficient and not any(m in reply for m in _THIN_EVIDENCE_MARKERS):
        missing.append("thin evidence is not flagged as provisional")
    if sufficient and not conflicts:
        if any(m in reply for m in ("sources disagree", "sources conflict")):
            missing.append("reply invents a conflict over sufficient, uncontested evidence")
    return _result(
        "evidence_status",
        not missing,
        "Reply flags conflicts and thin evidence as the evidence requires."
        if not missing
        else f"Reply does not: {'; '.join(missing)}.",
    )


# ---------------------------------------------------------------------------
# SG-0186/SG-0362 — terminology preservation (D-RQ3-3)
# ---------------------------------------------------------------------------

def check_terminology_preservation(
    reply: str, terms: list[str]
) -> dict[str, Any]:
    """Pass iff the reply uses every user term verbatim.

    Matching is case-insensitive: a term capitalised only because it
    starts a sentence is still the same term. A reply that renames
    a term ("Zorb" -> "the cache") fails. With no terms there is
    nothing to preserve, so the check passes vacuously.
    """
    lowered = (reply or "").lower()
    missing = [t for t in (terms or []) if t.lower() not in lowered]
    return _result(
        "terminology_preservation",
        not missing,
        "Reply preserves the user's terminology."
        if not missing
        else f"Reply does not preserve these terms: {', '.join(missing)}.",
    )


# ---------------------------------------------------------------------------
# SG-0192 — headings on long answers (D-RQ3-5)
# ---------------------------------------------------------------------------

_HEADING_LINE = re.compile(r"(?m)^\s*#{1,6}\s+\S")

# Pinned threshold (like the disclaimer max-1, D-RQ-9): a short reply
# without headings is fine; a long wall of text without headings
# fails. 300 words is roughly a screenful of prose.
HEADING_MIN_WORDS = 300


def check_headings(reply: str, *, min_words: int = HEADING_MIN_WORDS) -> dict[str, Any]:
    """Pass iff a long reply has at least one ATX heading.

    Replies under ``min_words`` pass vacuously — headings are for
    organising long answers, not for short ones.
    """
    reply = reply or ""
    words = len(reply.split())
    if words < min_words:
        return _result(
            "headings",
            True,
            f"Reply is short ({words} words); no headings needed.",
        )
    headings = _HEADING_LINE.findall(reply)
    return _result(
        "headings",
        len(headings) >= 1,
        f"Long reply ({words} words) has {len(headings)} heading(s)."
        if headings
        else f"Long reply ({words} words) has no headings.",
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
    # Response-quality / chat-behaviour cluster (SG-0488/0489/0495/0496/
    # 0497/0500/0501/0503/0505). Same contract as the eval-harness
    # checkers above: pure, deterministic, over fixture replies only.
    # Live-model quality is never claimed from these.
    "check_citation_grounding",
    "check_citation_accuracy",
    # Research-verification cluster (SG-0303): the one checker a
    # production path calls — as a flag, never a gate (D-RV-5).
    "check_reply_url_grounding",
    "cited_urls",
    "check_uncertainty_communication",
    "check_facts_vs_recommendations",
    "check_minimal_disclaimers",
    "check_no_repetition",
    "check_consistency",
    "check_format_preservation",
    "check_evidence_status",
    # Live-model response-quality stragglers (SG-0186/0362, SG-0192 —
    # D-RQ3-3/D-RQ3-5). Same contract as the eval-harness checkers
    # above: pure, deterministic, over fixture replies only.
    # Live-model quality is never claimed from these.
    "check_terminology_preservation",
    "check_headings",
    "HEADING_MIN_WORDS",
]
