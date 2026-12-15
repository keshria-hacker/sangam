"""Playwright route/event handlers must never be bare bound methods (FIN-10).

FIN-7's ruff PLW0108 auto-fix inlined every ``lambda route:
<list>.append(route)`` in the e2e scripts to a bare ``<list>.append``.
Playwright 1.64's ``wrap_handler`` does ``setattr(handler, ...)``, which
raises ``AttributeError`` on builtin bound methods — so the full smoke run
died at startup (line 1492) and the workspace-tabs run would die at its
first such site too. The fix (D-FIN10-1) routes every recording handler
through the scripts' ``_route_collector`` helper, a plain function.

This test scans the e2e scripts with ``ast`` and fails on any
``.route(...)`` / ``.on(...)`` call whose handler is a bare attribute
(``x.append``, ``x.extend``, ``self.method``, ...). Plain functions,
lambdas and names are fine. Non-vacuity: on the pre-fix tree it reports
the 25 broken sites (19 in verify_app_smoke.py, 6 in
verify_workspace_tabs.py).
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = [ROOT / "tests" / "e2e", ROOT / "scripts"]


def _handler_violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr in {"route", "on"}):
            continue
        handler = None
        if len(node.args) >= 2:
            handler = node.args[1]
        else:
            for kw in node.keywords:
                if kw.arg == "handler":
                    handler = kw.value
        if isinstance(handler, ast.Attribute):
            found.append(
                f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                f".{func.attr}(...) handler is a bare method reference "
                f"({ast.unparse(handler)}) — Playwright cannot wrap it"
            )
    return found


def test_no_bare_method_playwright_handlers():
    violations: list[str] = []
    for directory in SCAN_DIRS:
        for path in sorted(directory.glob("*.py")):
            violations.extend(_handler_violations(path))
    assert not violations, (
        "Playwright .route()/.on() handlers must be plain functions/lambdas, "
        "not bare bound methods (setattr fails on them):\n" + "\n".join(violations)
    )
