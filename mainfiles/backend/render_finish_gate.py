"""Finish gate for generated HTML (Phase 3 batch P3-53, D-P53-2/4).

The taste-skill ``gate.mjs`` mechanism, ported and adapted (MIT; see
the batch file P3-53 for the credit line): the finish is held until no
fixable FAIL is left, at most 3 rounds. After the third round with a
fixable FAIL still outstanding the gate reports "not converged"
honestly instead of passing silently (D-P53-2). The cap is hard.

This module is pure — no Playwright import, no I/O — so unit tests run
without a browser. The two callables are supplied by the caller:

  render(html, width) -> snapshot dict (see ``render_check`` for the
      snapshot shape). The production implementation is
      ``tests/e2e/probe_p3_53_render_check.py::render_html_snapshot``
      (headless Chromium at 1440/1024/820/768/390).
  fix(html, findings) -> str | None. The generator's fix for one round:
      corrected HTML, or None when it cannot fix the failing rules.
      A fix that returns the HTML unchanged counts as no progress and
      ends the gate as not-converged on that round.

``finish_generated_html`` is the artifact-generation finish-path entry
point (D-P53-4): the generation caller marks the artifact done only
when it returns ``done: True``. Its result carries the verdict, the
round count, the failing rules and the final report, so the caller
never has to guess why the finish was held.
"""
from __future__ import annotations

from collections.abc import Callable

from .render_check import WIDTHS, check_render

MAX_ROUNDS = 3


def run_render_finish_gate(check, fix=None, *, max_rounds: int = MAX_ROUNDS) -> dict:
    """Run the gate loop around a zero-argument ``check`` callable.

    ``check()`` returns a ``render_check`` report dict. ``fix`` (when
    given) is called as ``fix(findings)`` after a failed round and
    returns True when it made progress, False/None when it could not.
    Returns ``{verdict, rounds, report, failing_rules, reason}`` where
    verdict is "passed" or "not-converged" — never "passed" with a FAIL
    outstanding.
    """
    report = None
    rounds = 0
    reason = ""
    for round_no in range(1, max_rounds + 1):
        rounds = round_no
        report = check()
        if report["verdict"] == "passed":
            return {"verdict": "passed", "rounds": rounds, "report": report,
                    "failing_rules": [], "reason": ""}
        fixable = [f for f in report["findings"]
                   if f["severity"] == "FAIL" and f["fixable"]]
        if not fixable:
            reason = ("unfixable FAIL remains: "
                      + ", ".join(report["failing_rules"]))
            break
        if fix is None:
            reason = ("no fixer supplied; fixable FAIL remains: "
                      + ", ".join(report["failing_rules"]))
            break
        if round_no == max_rounds:
            reason = (f"still failing after {max_rounds} rounds: "
                      + ", ".join(report["failing_rules"]))
            break
        if not fix(report["findings"]):
            reason = (f"fixer made no progress on round {round_no}: "
                      + ", ".join(report["failing_rules"]))
            break
    return {"verdict": "not-converged", "rounds": rounds, "report": report,
            "failing_rules": report["failing_rules"] if report else [],
            "reason": reason}


def finish_generated_html(html: str, *, render: Callable, fix=None,  # noqa: PLR0913 — one finish call, all gate inputs named; a config object would hide them
                          source_values=None, label: str = "",
                          max_rounds: int = MAX_ROUNDS) -> dict:
    """Hold the finish of one generated HTML page behind the render check.

    ``render(html, width)`` collects one snapshot per width; ``fix`` (when
    given) is called as ``fix(html, findings)`` and returns corrected
    HTML or None. Returns ``{done, verdict, rounds, html, report,
    failing_rules, reason}`` — ``done`` is True only when the gate
    passed, i.e. no fixable FAIL is left.
    """
    state = {"html": html}

    def check():
        snapshots = []
        for width in WIDTHS:
            snap = render(state["html"], width)
            snap = dict(snap)
            snap["width"] = width
            if source_values is not None:
                snap["grounded_values"] = list(source_values)
            snapshots.append(snap)
        return check_render(snapshots, label=label)

    def _fix(findings):
        if fix is None:
            return False
        corrected = fix(state["html"], findings)
        if corrected is None or corrected == state["html"]:
            return False
        state["html"] = corrected
        return True

    outcome = run_render_finish_gate(check, _fix if fix is not None else None,
                                     max_rounds=max_rounds)
    outcome["done"] = outcome["verdict"] == "passed"
    outcome["html"] = state["html"]
    return outcome
