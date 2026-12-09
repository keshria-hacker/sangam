"""
security_scan.py — Phase 3 P3-7 (reference #77, defensive framing):
a defensive static code scanner for pasted or imported code.

Findings follow the evidence-chain shape (Finding → Path → Evidence):
every finding is ``{severity, rule, file, line, evidence,
recommendation}`` — what is wrong, where it is, the exact line that
shows it, and what to do instead. Nothing here executes the scanned
code, and nothing is persisted.

Rules (stdlib-only, no new dependencies):

* Hardcoded secrets — SHARED, not forked (D-P37-4): each line is run
  through ``memory.defense.secret_patterns``, the same pattern list
  the P3-1 pack scrubber uses via ``project_pack`` (``scan_text``). Evidence is the *redacted*
  line, so a scan report can never leak the secret it found.
* Injection sinks — ``eval``/``exec``/``Function(``, SQL built by
  string concatenation or interpolation, ``shell=True`` / ``shell:
  true``, template injection (``render_template_string`` with
  interpolation, ``innerHTML`` assignment, ``document.write``).
* Unsafe deserialization — ``pickle.load(s)``, ``marshal.load(s)``,
  ``yaml.load`` without a SafeLoader.
* Path traversal — ``open()``/``Path()``/``fs.readFile`` fed by a
  tainted value: a variable assigned from user input (request params,
  ``input()``, ``argv``, prompt answers) or built by concatenation.

Language is detected from the hint (``python``/``javascript``) or from
content (``def ``/``import `` vs ``function``/``const``/``require``);
secret and traversal rules run for both languages, the rest are
scoped to the detected language where they apply.

Honest limit: this is a heuristic line scanner with light taint
tracking, not a full data-flow analysis. A clean result means "no
known-bad pattern found", never "this code is safe". Findings are
advisory — the scanner never blocks, rewrites, or executes code.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .memory.defense import secret_patterns as _defense_secret_patterns

_SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}

# Taint sources: values that come from outside the program. A variable
# assigned from one of these is tracked and flagged when it reaches a
# file sink.
_TAINT_RE = re.compile(
    r"\b(request|argv|args|params|query|form|body|cookie|header)\b"
    r"|\b(input|prompt|readline)\s*\(",
    re.IGNORECASE,
)

# -- injection / deserialization / template patterns: (rule, severity,
#    compiled pattern, recommendation). ``line`` is the source line.
_PY_PATTERNS: list[tuple[str, str, re.Pattern, str]] = [
    ("injection-eval", "high", re.compile(r"(?<![\w.])eval\s*\("),
     "Do not evaluate untrusted strings as code. Parse the input with a "
     "safe parser (e.g. json.loads / ast.literal_eval) instead."),
    ("injection-eval", "high", re.compile(r"(?<![\w.])exec\s*\("),
     "Do not execute untrusted strings as code. Restructure so the "
     "executed logic is fixed code that takes data as arguments."),
    ("injection-sql", "high", re.compile(
        r"\bexecute\s*\(\s*f[\"']"),
     "Build SQL with parameter placeholders (e.g. cursor.execute(sql, "
     "(value,))) instead of interpolating values into the query."),
    # Concatenation / %-format / .format() AFTER the closing quote of
    # the SQL string — the operator must sit outside the literal, so
    # the safe parameterized form execute("... %s", (value,)) stays
    # silent (its % lives inside the string, the value is an argument).
    ("injection-sql", "high", re.compile(
        r"(?i)\bexecute\s*\(\s*[\"'][^\"']*\b(SELECT|INSERT|UPDATE|DELETE)"
        r"\b[^\"']*[\"']\s*\+\s*(?!\s*[\"'])"),
     "Build SQL with parameter placeholders instead of concatenating "
     "values into the query string."),
    ("injection-sql", "high", re.compile(
        r"(?i)\bexecute\s*\(\s*[\"'][^\"']*\b(SELECT|INSERT|UPDATE|DELETE)"
        r"\b[^\"']*[\"']\s*%"),
     "Build SQL with parameter placeholders instead of formatting "
     "values into the query string."),
    ("injection-sql", "high", re.compile(
        r"(?i)\bexecute\s*\(\s*[\"'][^\"']*\b(SELECT|INSERT|UPDATE|DELETE)"
        r"\b[^\"']*[\"']\s*\.format\s*\([^)]+\)"),
     "Build SQL with parameter placeholders instead of formatting "
     "values into the query string."),
    ("injection-sql", "high", re.compile(
        r"(?i)[\"']\s*(SELECT|INSERT|UPDATE|DELETE)\b[^\"']*[\"']\s*\+\s*(?!\s*[\"'])"),
     "Build SQL with parameter placeholders instead of concatenating "
     "values into the query string."),
    ("injection-sql", "high", re.compile(
        r"(?i)[\"']\s*(SELECT|INSERT|UPDATE|DELETE)\b[^\"']*[\"']\s*%"),
     "Build SQL with parameter placeholders instead of formatting "
     "values into the query string."),
    ("injection-sql", "high", re.compile(
        r"(?i)[\"']\s*(SELECT|INSERT|UPDATE|DELETE)\b[^\"']*[\"']\s*\.format\s*\([^)]+\)"),
     "Build SQL with parameter placeholders instead of formatting "
     "values into the query string."),
    ("injection-sql", "high", re.compile(
        r"(?i)f[\"']\s*(SELECT|INSERT|UPDATE|DELETE)\b"),
     "Build SQL with parameter placeholders instead of interpolating "
     "values into the query string."),
    ("injection-shell", "high", re.compile(r"\bshell\s*=\s*True\b"),
     "Avoid shell=True: pass the command as a list of arguments so no "
     "shell interprets user-controlled text."),
    ("injection-template", "medium", re.compile(
        r"render_template_string\s*\(\s*f[\"']"),
     "Do not render untrusted strings as templates. Render a fixed "
     "template file and pass user data as template variables."),
    ("injection-template", "medium", re.compile(
        r"render_template_string\s*\([^)]*\+"),
     "Do not render untrusted strings as templates. Render a fixed "
     "template file and pass user data as template variables."),
    ("unsafe-deserialization", "high", re.compile(r"\bpickle\.loads?\s*\("),
     "Never unpickle untrusted data — it can execute arbitrary code. "
     "Use a safe format such as JSON instead."),
    ("unsafe-deserialization", "high", re.compile(r"\bmarshal\.loads?\s*\("),
     "Never load untrusted data with marshal — it can execute arbitrary "
     "code. Use a safe format such as JSON instead."),
    # NOTE: yaml.load is NOT in this table: it needs the negative
    # SafeLoader check, handled explicitly in scan_code below.
]

_JS_PATTERNS: list[tuple[str, str, re.Pattern, str]] = [
    ("injection-eval", "high", re.compile(r"(?<![\w.])eval\s*\("),
     "Do not evaluate untrusted strings as code. Parse the input with "
     "JSON.parse or a purpose-built parser instead."),
    ("injection-eval", "high", re.compile(r"\bnew\s+Function\s*\("),
     "Do not build functions from untrusted strings. Use fixed code "
     "that takes the input as data instead."),
    ("injection-sql", "high", re.compile(
        r"(?i)\b(query|execute)\s*\(\s*`[^`]*\$\{"),
     "Build SQL with parameter placeholders instead of interpolating "
     "values into the query string."),
    ("injection-sql", "high", re.compile(
        r"(?i)[\"'`]\s*(SELECT|INSERT|UPDATE|DELETE)\b[^\"'`]*[\"'`]\s*\+\s*(?!\s*[\"'`])"),
     "Build SQL with parameter placeholders instead of concatenating "
     "values into the query string."),
    ("injection-shell", "high", re.compile(
        r"\b(exec|execSync|spawn|spawnSync)\s*\([^)]*shell\s*:\s*true"),
     "Avoid shell: true: pass the command as a list of arguments so no "
     "shell interprets user-controlled text."),
    ("injection-shell", "high", re.compile(r"\bchild_process\s*\.\s*exec\s*\("),
     "child_process.exec runs through a shell: prefer execFile/spawn "
     "with an argument list, and never pass untrusted text to it."),
    ("injection-template", "medium", re.compile(
        r"\binnerHTML\s*\+?=\s*`[^`]*\$\{"),
     "Do not inject untrusted text as HTML. Set textContent, or escape "
     "the value before inserting it into the page."),
    ("injection-template", "medium", re.compile(
        r"\binnerHTML\s*\+?=\s*[^;]*\+"),
     "Do not inject untrusted text as HTML. Set textContent, or escape "
     "the value before inserting it into the page."),
    ("injection-template", "medium", re.compile(r"\bdocument\.write\s*\("),
     "Do not write untrusted text into the document. Build DOM nodes "
     "with textContent instead."),
]

_SECRET_SEVERITY = {"block": "high", "redact": "low"}
_SECRET_RECOMMENDATION = (
    "Remove the credential from the code. Load it from an environment "
    "variable or a secret store at runtime, and rotate it if it was "
    "ever committed."
)
_EMAIL_RECOMMENDATION = (
    "Avoid committing personal email addresses in code; use a "
    "placeholder or configuration value instead."
)

_OPEN_RE = re.compile(r"\b(open|Path)\s*\(")
_READFILE_RE = re.compile(r"\b(readFile|readFileSync|createReadStream)\s*\(")
_ASSIGN_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|:)\s*[^=]")


def _detect_language(code: str, hint: str | None) -> str:
    """Return 'python' or 'javascript' from the hint or the content."""
    hinted = (hint or "").strip().lower()
    if hinted in ("python", "py"):
        return "python"
    if hinted in ("javascript", "js", "typescript", "ts"):
        return "javascript"
    js_markers = ("function ", "const ", "let ", "require(", "=>",
                  "console.", "document.", "module.exports")
    py_markers = ("def ", "import ", "from ", "print(", "self.", "elif ")
    js_score = sum(1 for m in js_markers if m in code)
    py_score = sum(1 for m in py_markers if m in code)
    return "javascript" if js_score > py_score else "python"


def _tainted_names(lines: list[str]) -> set[str]:
    """Variable names assigned from a taint source on an earlier line."""
    tainted: set[str] = set()
    for line in lines:
        if _TAINT_RE.search(line):
            match = _ASSIGN_RE.search(line)
            if match:
                tainted.add(match.group(1))
    return tainted


@dataclass
class _ScanState:
    """Per-scan mutable state shared by the line helpers."""

    findings: list[dict] = field(default_factory=list)
    seen: set[tuple[str, int]] = field(default_factory=set)
    display_file: str = "<pasted code>"
    tainted: set[str] = field(default_factory=set)
    language: str = "python"


def _add_finding(state: _ScanState, line_no: int, finding: dict) -> None:
    """Append a finding unless this (rule, line) already fired.

    ``finding`` carries severity/rule/evidence/recommendation; the
    file and line are filled in here from the scan state.
    """
    key = (finding["rule"], line_no)
    if key in state.seen:
        return
    state.seen.add(key)
    state.findings.append({
        **finding,
        "file": state.display_file,
        "line": line_no,
    })


def _match_patterns(state: _ScanState, line: str, line_no: int,
                    patterns: list[tuple[str, str, re.Pattern, str]]) -> None:
    """Fire each (rule, severity, pattern, recommendation) once per line."""
    for rule, severity, pattern, recommendation in patterns:
        if pattern.search(line):
            _add_finding(state, line_no, {
                "severity": severity, "rule": rule,
                "evidence": line.strip(),
                "recommendation": recommendation,
            })


def _check_yaml_load(state: _ScanState, line: str, line_no: int) -> None:
    """yaml.load without a SafeLoader (needs the negative check)."""
    if ("yaml.load(" in line and "SafeLoader" not in line
            and "safe_load" not in line):
        _add_finding(state, line_no, {
            "severity": "high", "rule": "unsafe-deserialization",
            "evidence": line.strip(),
            "recommendation": (
                "Use yaml.safe_load (or yaml.load with SafeLoader) — "
                "plain yaml.load can construct arbitrary objects from "
                "untrusted input."
            ),
        })


def _scan_line_secrets(state: _ScanState, line: str, line_no: int) -> None:
    """Secret shapes from the shared memory.defense list (D-P37-4).

    Each pattern is tried against the ORIGINAL line (not
    sequentially-redacted text) so two shapes on one line — e.g.
    token = "ghp_..." matching both the assignment shape and the
    GitHub-token shape — are both reported. Evidence is the line with
    every match redacted, so the report never leaks the secret.
    """
    redacted = line
    for name, pattern, severity in _defense_secret_patterns():
        if not pattern.search(line):
            continue
        redacted = pattern.sub("[REDACTED]", redacted)
        _add_finding(state, line_no, {
            "severity": _SECRET_SEVERITY[severity],
            "rule": f"secret-{name}",
            "evidence": redacted.strip(),
            "recommendation": (
                _EMAIL_RECOMMENDATION if name == "email"
                else _SECRET_RECOMMENDATION
            ),
        })


def _check_traversal(state: _ScanState, line: str, line_no: int) -> None:
    """Flag file sinks fed by tainted values or concatenation."""
    sink = (_OPEN_RE.search(line) if state.language == "python"
            else _READFILE_RE.search(line))
    if not sink:
        return
    arg = line[sink.end():]
    used_tainted = any(
        re.search(rf"\b{re.escape(name)}\b", arg) for name in state.tainted)
    concatenated = "+" in arg or "${" in arg
    taint_word = _TAINT_RE.search(arg)
    if not (used_tainted or concatenated or taint_word):
        return
    _add_finding(state, line_no, {
        "severity": "high" if (used_tainted or taint_word) else "medium",
        "rule": "path-traversal",
        "evidence": line.strip(),
        "recommendation": (
            "Validate the path before opening it: resolve it against an "
            "allowed directory and reject paths that escape it, and never "
            "open a user-supplied path verbatim."
        ),
    })


def scan_code(
    code: str,
    language: str | None = None,
    filename: str | None = None,
) -> dict:
    """Scan ``code`` and return {"language", "findings", "summary"}.

    Findings are sorted high → medium → low, then by line, and each
    carries {severity, rule, file, line, evidence, recommendation}.
    ``file`` is the given filename or "<pasted code>".
    """
    text = code or ""
    lang = _detect_language(text, language)
    lines = text.splitlines()
    state = _ScanState(
        display_file=filename or "<pasted code>",
        tainted=_tainted_names(lines),
        language=lang,
    )
    patterns = _PY_PATTERNS if lang == "python" else _JS_PATTERNS
    # eval/exec are language-agnostic dangers; run the other
    # language's eval patterns too so a mis-detected snippet is not
    # silently missed. (SQL/shell/template rules stay language-scoped.)
    eval_rules = [p for p in (_PY_PATTERNS if lang == "javascript" else _JS_PATTERNS)
                  if p[0] == "injection-eval"]

    for line_no, line in enumerate(lines, start=1):
        stripped = line.strip()
        # Code-pattern rules skip blank lines and comments; the secret
        # scan below still runs on every line (a pasted secret in a
        # comment is still a leaked secret).
        is_comment = (not stripped or stripped.startswith("#")
                      or stripped.startswith("//"))
        if not is_comment:
            _match_patterns(state, line, line_no, patterns)
            _match_patterns(state, line, line_no, eval_rules)
        _check_yaml_load(state, line, line_no)
        _scan_line_secrets(state, line, line_no)
        _check_traversal(state, line, line_no)

    findings = state.findings
    findings.sort(key=lambda f: (_SEVERITY_RANK[f["severity"]], f["line"], f["rule"]))
    by_severity = {
        level: sum(1 for f in findings if f["severity"] == level)
        for level in ("high", "medium", "low")
    }
    return {
        "language": lang,
        "findings": findings,
        "summary": {"total": len(findings), "by_severity": by_severity},
    }
