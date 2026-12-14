"""Deterministic completeness assessment for generated code files (SG-0246).

A generated file is *complete* when it (a) parses in its language,
(b) carries no truncation/placeholder marker standing in for omitted
code, and (c) round-trips byte-identically through save/reopen (the
round-trip is proven by the route + browser checks, not by this
module — this module only answers (a) and (b)).

The detector is deliberately conservative: it flags markers that
stand in for omitted content, never ordinary code. In particular
these are NOT flagged: ``...`` (Ellipsis) used inside a real
expression, a lone ``pass`` body, and ordinary TODO comments on real
code. What IS flagged:

* Python: a syntax error (truncation usually breaks parsing); a
  function/method/class whose body is only ``...``,
  ``raise NotImplementedError(...)``, or a ``TODO: implement``-style
  comment plus ``pass`` — i.e. a stub standing in for the real body.
* JS/TS: unbalanced ``{}``/``()``/``[]`` after masking strings and
  comments (the same masking the JS extractor uses), and a function
  whose body is only ``// TODO: implement`` / ``throw new
  Error('not implemented')`` / ``...``.
* Any language: a comment line that is only ``...``, or that says
  ``<snip>``, ``omitted for brevity``, ``... rest of the file`` /
  ``rest of ... omitted`` — the model telling the reader code was
  left out.

A flagged file is never blocked and never silently fixed: the
code-document save returns the assessment alongside the saved
artifact and the UI warns. Whether a live provider actually
generates a complete file on request stays BLOCKED (D-CODE-1) and
is never claimed from this fixture check.
"""
from __future__ import annotations

import ast
import re

from ..code_extract_js import _mask_strings_and_comments as _mask_js

MAX_ISSUES = 10

_PYTHON_LANGS = {"py", "python"}
_JS_LANGS = {"js", "javascript", "jsx", "mjs", "cjs", "ts", "typescript", "tsx"}

# A comment line that says code was left out (case-insensitive).
# Deliberately NOT "any comment ending in ...": ordinary prose
# ("# handle edge cases...") is not an omission marker.
_OMISSION_COMMENT = re.compile(
    r"(?:<snip\b|snippet omitted|omitted for brevity"
    r"|\.\.\.\s*rest of|\brest of .* omitted\b"
    r"|\bcode omitted\b)",
    re.IGNORECASE,
)

# "TODO: implement this / fill in / complete" — only a stub marker
# when it is the whole body (see _python_stub_issues); on real code
# an ordinary TODO is not flagged.
_TODO_IMPLEMENT = re.compile(
    r"TODO\s*:?\s*(implement|fill in|complete|add (the )?implementation|write)",
    re.IGNORECASE,
)


def _normalise_language(language: str | None) -> str:
    lang = (language or "").strip().lower().lstrip(".")
    if lang in _PYTHON_LANGS:
        return "python"
    if lang in _JS_LANGS:
        return "javascript"
    return "generic"


def _omission_line_issues(lines: list[str]) -> list[str]:
    """Line-level omission markers, any language."""
    issues = []
    for i, line in enumerate(lines, start=1):
        stripped = line.strip()
        # A line that is exactly "...": never real code on its own
        # (an Ellipsis in an expression — `x = ...`, `def f(x=...)` —
        # is a different line shape and is NOT flagged).
        if stripped == "...":
            issues.append(f"line {i}: placeholder '...' stands in for omitted code")
            continue
        # A comment line that is only "..." (py/js/shell-style comments).
        if re.match(r"^(//|#|--|;)\s*\.\.\.\s*$", stripped):
            issues.append(f"line {i}: placeholder '...' stands in for omitted code")
            continue
        # A "<snip>" / "omitted for brevity" / "... rest of the file"
        # line is a placeholder with or without a comment prefix.
        if _OMISSION_COMMENT.search(stripped):
            issues.append(f"line {i}: omission marker {stripped[:60]!r}")
    return issues


def _is_ellipsis(node: ast.AST) -> bool:
    return (isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and node.value.value is Ellipsis)


def _is_not_implemented_raise(node: ast.AST) -> bool:
    if not isinstance(node, ast.Raise) or node.exc is None:
        return False
    exc = node.exc
    if isinstance(exc, ast.Call):
        exc = exc.func
    return isinstance(exc, ast.Name) and exc.id == "NotImplementedError"


def _python_stub_issues(text: str, tree: ast.AST) -> list[str]:
    """Functions/classes whose body is only a stub."""
    issues = []
    lines = text.split("\n")
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        body = [s for s in node.body
                if not (isinstance(s, ast.Expr)
                        and isinstance(s.value, ast.Constant)
                        and isinstance(s.value.value, str))]
        if not body:
            continue
        meaningful = [s for s in body
                      if not (isinstance(s, ast.Pass)
                              or _is_ellipsis(s)
                              or _is_not_implemented_raise(s))]
        if meaningful:
            continue
        # The whole body is pass / ... / raise NotImplementedError.
        # That is a stub only when something says so: an ellipsis or
        # NotImplemented raise is self-evident; a bare `pass` is a
        # stub only with a TODO-implement comment in the body.
        segment = "\n".join(
            lines[node.lineno - 1:getattr(node, "end_lineno", node.lineno) or node.lineno])
        if any(_is_ellipsis(s) or _is_not_implemented_raise(s) for s in body):
            kind = "function" if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else "class"
            issues.append(f"{kind} {node.name!r} (line {node.lineno}) is an unimplemented stub")
        elif _TODO_IMPLEMENT.search(segment):
            kind = "function" if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else "class"
            issues.append(f"{kind} {node.name!r} (line {node.lineno}) is a TODO stub")
    return issues


def _js_balance_issues(text: str) -> list[str]:
    """Unbalanced delimiters after masking strings/comments."""
    masked = _mask_js(text)
    pairs = {"{": "}", "(": ")", "[": "]"}
    closers = {"}": "{", ")": "(", "]": "["}
    # P23-PERF: running line counter — counting newlines from the
    # start for every opener was quadratic (367 KB JS = 4.5 s CPU).
    # Line numbers are identical to the count-from-start form.
    stack: list[tuple[str, int]] = []
    line = 1
    for ch in masked:
        if ch == "\n":
            line += 1
        elif ch in pairs:
            stack.append((ch, line))
        elif ch in closers:
            if stack and stack[-1][0] == closers[ch]:
                stack.pop()
            else:
                return [f"unbalanced {ch!r} at line {line}"]
    if stack:
        opener, line = stack[-1]
        return [f"unbalanced {opener!r} opened at line {line} (file ends mid-block — likely truncated)"]
    return []


_JS_STUB_BODY = re.compile(
    r"^\s*(?://\s*TODO\s*:?\s*(implement|fill in|complete)|"
    r"throw new Error\(['\"]not implemented['\"]\)|"
    r"\.\.\.)\s*;?\s*$",
    re.IGNORECASE,
)


def _js_stub_issues(text: str) -> list[str]:
    """Function bodies that are only a TODO / not-implemented / ... .

    Best-effort brace walk over the masked text: for each
    ``function name(...) { ... }`` / ``name = (...) => { ... }`` /
    ``method(...) { ... }`` body, flag it when the body (comments
    stripped) holds nothing but a stub marker. Brace matching runs
    on the masked text (strings/comments cannot fake a brace); the
    body CONTENT is read back from the original text, because the
    masker blanks comment contents — the TODO wording lives only
    in the original.
    """
    masked = _mask_js(text)
    issues = []
    # P23-PERF: matches arrive in order, so line numbers advance
    # incrementally instead of counting from the start per stub.
    scanned_to = 0
    scanned_line = 1
    header = re.compile(
        r"(?:function\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)|"
        r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>|"
        r"^\s*(?:public|private|protected|static|async|get|set|\*)*\s*([A-Za-z_$][\w$]*)\s*\([^)]*\))"
        r"\s*\{", re.MULTILINE)
    # P23-PERF: one stack pass pairs every "{" with its matching
    # "}" (single bracket type, so this is exactly the old per-header
    # depth walk); re-walking from each header was quadratic on
    # nested code (2,000 nested functions, 30 KB = 4.1 s CPU).
    brace_match: dict[int, int] = {}
    open_stack: list[int] = []
    for i, ch in enumerate(masked):
        if ch == "{":
            open_stack.append(i)
        elif ch == "}" and open_stack:
            brace_match[open_stack.pop()] = i
    for match in header.finditer(masked):
        name = match.group(1) or match.group(2) or match.group(3) or "?"
        if name in {"if", "for", "while", "switch", "catch", "function"}:
            continue
        close = brace_match.get(match.end() - 1)
        body_end = close if close is not None else len(text)
        # A body line counts as real code only when it is not a
        # comment and not itself a stub marker (a `throw new
        # Error('not implemented')` line is the stub, not content).
        # Lines are scanned in place and the scan stops at the first
        # meaningful line, instead of slicing/splitting the whole
        # body per header (also quadratic when nested).
        meaningful = False
        has_stub_marker = False
        pos = match.end()
        while pos <= body_end:
            nl = text.find("\n", pos, body_end)
            line_end = body_end if nl == -1 else nl
            stripped = text[pos:line_end].strip()
            if stripped:
                if _JS_STUB_BODY.match(stripped):
                    has_stub_marker = True
                elif not stripped.startswith("//"):
                    meaningful = True
                    break
            if nl == -1:
                break
            pos = nl + 1
        if meaningful:
            continue
        if has_stub_marker:
            scanned_line += masked.count("\n", scanned_to, match.start())
            scanned_to = match.start()
            line_no = scanned_line
            issues.append(f"function {name!r} (line {line_no}) is an unimplemented stub")
    return issues


def assess_code_completeness(content: str, language: str | None = None) -> dict:
    """Assess one generated code file. Returns {"complete", "issues"}.

    ``issues`` is capped at MAX_ISSUES and names the problem and its
    line where known. An empty/whitespace-only file is incomplete.
    Unknown languages get the generic (line-marker) checks only.
    """
    text = content or ""
    lines = text.split("\n")
    issues: list[str] = []
    if not text.strip():
        return {"complete": False, "issues": ["file is empty"]}
    lang = _normalise_language(language)
    issues.extend(_omission_line_issues(lines))
    if lang == "python":
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            issues.append(
                f"does not parse as Python: {exc.msg} (line {exc.lineno or '?'})")
        else:
            issues.extend(_python_stub_issues(text, tree))
    elif lang == "javascript":
        issues.extend(_js_balance_issues(text))
        issues.extend(_js_stub_issues(text))
    issues = issues[:MAX_ISSUES]
    return {"complete": not issues, "issues": issues}


__all__ = ["assess_code_completeness", "MAX_ISSUES"]
