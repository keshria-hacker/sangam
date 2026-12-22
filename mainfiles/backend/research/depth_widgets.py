"""research/depth_widgets.py — Phase 3 P3-40 (#82 Vane, ADAPT).

Three idea-level adaptations from Vane (MIT, no code copied):

1. Depth dial — Speed / Balanced / Deep. Depth is a user-visible
   dial, not a hidden setting: each mode maps honestly to search
   breadth, results kept per query, pages read (fetch cap), word
   budget, run mode, and report detail (see ``DEPTH_MODES``). The
   runner enforces the mapping in ``run_job``; a mode is never a
   label that changes nothing.
2. Domain-scoped search — an optional domain allow-list on a run.
   Invalid domains are rejected, never silently ignored
   (``validate_domains`` raises naming the bad entries); matching is
   exact-host or subdomain.
3. Answer widgets — lightweight cards rendered inline in answers
   for structured quick lookups. Calculation only in this batch:
   a deterministic local AST evaluation, no model call. Weather /
   stock widgets are deliberately NOT shipped — Sangam has no live
   weather or stock data source, so any figure would be fabricated.
"""
from __future__ import annotations

import ast
import math
import re
from urllib.parse import urlparse

# ---------------------------------------------------------------- depth dial

# D-P340-2: the exact mapping, shown in the UI and stored on the job.
#   breadth      — sub-questions planned per run
#   depth        — follow-up depth levels (standard pipeline) / tree depth (deep)
#   max_results  — search results KEPT per query (truncated before fetching)
#   max_sources  — distinct URLs actually fetched (read) per run
#   word_budget  — learnings word budget for the run
#   run_mode     — "standard" pipeline or "deep" recursive tree
#   report_detail — "summary" skips Synthesis + per-question sections
DEPTH_MODES: dict[str, dict] = {
    "speed": {
        "breadth": 2,
        "depth": 1,
        "max_results": 3,
        "max_sources": 4,
        "word_budget": 500,
        "run_mode": "standard",
        "report_detail": "summary",
    },
    "balanced": {
        "breadth": 4,
        "depth": 2,
        "max_results": 5,
        "max_sources": 10,
        "word_budget": 2000,
        "run_mode": "standard",
        "report_detail": "full",
    },
    "deep": {
        "breadth": 6,
        "depth": 3,
        "max_results": 8,
        "max_sources": 20,
        "word_budget": 5000,
        "run_mode": "deep",
        "report_detail": "full",
    },
}

DEFAULT_DEPTH_MODE = "balanced"

DEPTH_HINTS: dict[str, str] = {
    "speed": "Speed — quick answers: 2 questions, up to 3 results each, 4 pages read, short summary report.",
    "balanced": "Balanced — everyday searches: 4 questions, up to 5 results each, 10 pages read, full report.",
    "deep": "Deep — deep research: 6 questions, up to 8 results each, 20 pages read, recursive tree, full report.",
}


def resolve_depth_mode(name: str | None) -> dict:
    """Strict resolver: unknown names raise (the route turns this
    into a 422). ``None``/empty means the default, balanced."""
    key = (name or "").strip().lower() or DEFAULT_DEPTH_MODE
    if key not in DEPTH_MODES:
        raise ValueError(
            f"unknown depth mode {name!r} — choose one of: "
            + ", ".join(sorted(DEPTH_MODES))
        )
    return {"mode": key, **DEPTH_MODES[key]}


def depth_mode_or_default(name: str | None) -> dict:
    """Lenient resolver for stored values (legacy rows): an unknown
    stored mode degrades to balanced instead of failing the run."""
    try:
        return resolve_depth_mode(name)
    except ValueError:
        return {"mode": DEFAULT_DEPTH_MODE, **DEPTH_MODES[DEFAULT_DEPTH_MODE]}


# ------------------------------------------------------- domain allow-list

MAX_DOMAINS = 10
_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_TLD = re.compile(r"^[a-z]{2,}$")


def validate_domains(domains) -> list[str]:
    """Normalise + validate a domain allow-list. Returns the
    normalised list (lowercase, deduped, order kept). Raises
    ``ValueError`` naming every bad entry — a bad domain is never
    silently dropped, because a silently-dropped domain would widen
    the search beyond what the user asked for.

    Each entry must be a bare domain: no scheme, no path/query/
    fragment, no port, no wildcard, no ``@``; 2+ labels; TLD >= 2
    letters; total <= 253 chars; at most 10 domains."""
    if domains is None:
        return []
    if isinstance(domains, str) or not isinstance(domains, (list, tuple)):
        raise TypeError("domains must be a list of domain names")
    bad: list[str] = []
    good: list[str] = []
    for entry in domains:
        raw = entry if isinstance(entry, str) else ""
        value = raw.strip().lower()
        ok = True
        if (
            not value
            or len(value) > 253
            or "://" in value
            or any(ch in value for ch in ("/", "?", "#", ":", "@", "*", " ", "_"))
            or value.startswith((".", "-"))
            or value.endswith((".", "-"))
            or ".." in value
        ):
            ok = False
        else:
            labels = value.split(".")
            if (
                len(labels) < 2
                or not _TLD.match(labels[-1])
                or not all(_LABEL.match(label) for label in labels)
            ):
                ok = False
        if not ok:
            bad.append(raw)
        elif value not in good:
            good.append(value)
    if bad:
        raise ValueError(
            "invalid domain(s) in allow-list: " + ", ".join(bad)
            + " — use bare domains such as example.com"
        )
    if len(good) > MAX_DOMAINS:
        raise ValueError(f"at most {MAX_DOMAINS} domains in the allow-list")
    return good


def domain_in_scope(url: str, domains: list[str] | None) -> bool:
    """True when ``url``'s host is one of ``domains`` or a subdomain
    of one. An empty allow-list means "all web" (no scope)."""
    if not domains:
        return True
    try:
        host = (urlparse(url or "").hostname or "").lower()
    except ValueError:
        return False
    if not host:
        return False
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def _result_url(result) -> str:
    if isinstance(result, dict):
        return result.get("url") or ""
    return getattr(result, "url", "") or ""


def filter_results_to_domains(results, domains: list[str] | None):
    """Keep only in-scope results (dicts or SearchResult objects).
    Preserves order and the input type of each item."""
    if not domains:
        return list(results or [])
    return [r for r in (results or []) if domain_in_scope(_result_url(r), domains)]


# --------------------------------------------------------- calculation widget

# D-P340-5: deterministic local evaluation, no model call. Only
# numbers and arithmetic operators — no names, no attribute access,
# no function calls, so no code can be smuggled through the widget.
_ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
_ALLOWED_UNARY = (ast.UAdd, ast.USub)
_MAX_EXPONENT = 100

_CALC_PREFIX = re.compile(
    r"^\s*(?:what\s+is|calculate|compute|work\s+out|evaluate)\s+[:\-]?\s*(.+?)\s*\??\s*$",
    re.IGNORECASE,
)
_CALC_SUFFIX = re.compile(r"^\s*(.+?)\s*=\s*\??\s*$")
_PERCENT_OF = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*%\s+of\s+(\d+(?:\.\d+)?)\s*\??\s*$", re.IGNORECASE
)
_EXPR_CHARS = re.compile(r"^[0-9+\-*/().%\s^×÷x]+$")
_BARE_EXPR = re.compile(r"^\s*\(?\s*\d[\d\s+\-*/().%^×÷x]*\d\s*\)?\s*\??\s*$")


def _format_number(value: float) -> str:
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    text = f"{value:.10g}"
    return text


def _eval_ast(node: ast.AST) -> float:  # noqa: PLR0911, PLR0912 — one branch per operator by design
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        raise ValueError("not a number")
    if isinstance(node, ast.BinOp) and isinstance(node.op, _ALLOWED_BINOPS):
        left = _eval_ast(node.left)
        right = _eval_ast(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right  # ZeroDivisionError propagates -> no widget
        if isinstance(node.op, ast.FloorDiv):
            return left // right
        if isinstance(node.op, ast.Mod):
            return left % right
        if isinstance(node.op, ast.Pow):
            if abs(right) > _MAX_EXPONENT or abs(left) > 1e6:
                raise ValueError("exponent too large")
            result = left ** right
            if abs(result) > 1e15:
                raise ValueError("result too large")
            return result
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, _ALLOWED_UNARY):
        value = _eval_ast(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    raise ValueError("unsupported expression")


def evaluate_calculation(expression: str) -> dict | None:  # noqa: PLR0911 — one early-None per rejection by design
    """Safely evaluate one arithmetic expression. Returns
    ``{"expression", "result", "result_text"}`` or ``None`` when the
    expression is not evaluable (unparseable, division by zero,
    overflow-prone) — the caller then shows no widget and the model
    answers normally, never a wrong card."""
    if not isinstance(expression, str):
        return None
    normalised = (
        expression.strip()
        .replace("×", "*")
        .replace("÷", "/")
        .replace("^", "**")
    )
    # A lone "x" between digits is multiplication ("6 x 7").
    normalised = re.sub(r"(?<=\d)\s*x\s*(?=\d)", " * ", normalised)
    # "%" only as a trailing percent ("50%") — "50% of 240" is handled
    # by _PERCENT_OF before this; a bare "%" elsewhere is modulo only
    # when it sits between two numbers, which the AST already allows.
    if not normalised or len(normalised) > 200:
        return None
    if not re.fullmatch(r"[0-9+\-*/().%\s*]+", normalised):
        return None
    try:
        tree = ast.parse(normalised, mode="eval")
    except SyntaxError:
        return None
    try:
        value = _eval_ast(tree)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    if math.isnan(value) or value in (float("inf"), float("-inf")):
        return None
    display = re.sub(r"\s+", " ", normalised).strip()
    return {
        "expression": display,
        "result": value,
        "result_text": _format_number(value),
    }


def detect_calculation(text: str) -> dict | None:  # noqa: PLR0911 — one early-None per non-calculation shape by design
    """Find one arithmetic question in ``text`` and evaluate it.
    Returns the calculation widget dict (``kind`` included) or None.
    Shapes: bare ``6*7``, ``what is 6*7?``, ``calculate …``,
    ``compute …``, ``6*7 =``, ``15% of 240``. Anything with letters
    other than the recognised prefixes, or with a second sentence,
    is not a calculation — the model handles it."""
    if not isinstance(text, str) or not text.strip():
        return None
    stripped = text.strip()
    # One question only: strip a trailing "." / "?" first; any
    # remaining "." that is not part of a decimal (digit.digit) means
    # prose with a second sentence, not a sum.
    core = stripped.rstrip(".?").strip()
    if re.search(r"\.(?!\d)|\d\.(?!\d)", core):
        return None
    percent = _PERCENT_OF.match(core)
    if percent:
        try:
            value = float(percent.group(1)) / 100.0 * float(percent.group(2))
        except ValueError:
            return None
        return {
            "kind": "calculation",
            "expression": f"{percent.group(1)}% of {percent.group(2)}",
            "result": value,
            "result_text": _format_number(value),
        }
    candidate: str | None = None
    prefix = _CALC_PREFIX.match(core)
    if prefix:
        candidate = prefix.group(1)
    elif _CALC_SUFFIX.match(core):
        candidate = _CALC_SUFFIX.match(core).group(1)
    elif _BARE_EXPR.match(core) and _EXPR_CHARS.match(core):
        candidate = core
    if candidate is None:
        return None
    # A trailing "=" on a prefixed question ("what is 6*7 =") is not
    # part of the expression.
    candidate = candidate.rstrip("=").strip()
    # The candidate must contain an operator and at least two numbers.
    if not re.search(r"[+\-*/%^×÷x]", candidate):
        return None
    if len(re.findall(r"\d+(?:\.\d+)?", candidate)) < 2:
        return None
    if not _EXPR_CHARS.match(candidate):
        return None
    evaluated = evaluate_calculation(candidate)
    if evaluated is None:
        return None
    return {"kind": "calculation", **evaluated}


def answer_widgets_for(text: str) -> list[dict]:
    """Widgets for a user message. Calculation only in this batch
    (D-P340-1): weather/stocks have no live source in Sangam, so no
    widget is invented for them. At most one widget per message."""
    widget = detect_calculation(text)
    return [widget] if widget else []
