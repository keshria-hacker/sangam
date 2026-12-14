"""Render checker for generated HTML (Phase 3 batch P3-53, D-P53-1/3/5).

The rendered counterpart to the static design-slop rules: where
``scripts/design-slop-check.py`` judges source text, this module judges
what headless Chromium actually rendered — at the taste-skill widths
1440 / 1024 / 820 / 768 / 390 — and prints PASS/WARN/FAIL per rule.

Mechanisms ported and adapted from Leonxlnx/taste-skill's
``consistency.mjs`` + ``gate.mjs`` (MIT; see the batch file P3-53 for the
credit line): per-width PASS/WARN/FAIL checks, and holding the finish
until no fixable FAIL is left. No upstream code is copied; the rule set
is Sangam's own (playbook P-01…P-24, gate items 9–10) and the harness is
Sangam's Python Playwright stack. The checker is the *rendered*
counterpart to the static slop rules — static rules stay in
``design-slop-check.py``; rendered rules live here (D-P53-1).

The checker is pure: it takes rendered snapshots (dicts) and returns
findings. It never imports Playwright, so unit tests run without a
browser. The snapshots are collected by
``tests/e2e/probe_p3_53_render_check.py`` (one entry point for artifact
HTML, generated pages and theme previews, D-P53-3).

Snapshot shape (one dict per width)::

    {
      "width": 1440,
      "text": "...visible body text...",
      "visuals": [{"el": "IMG.hero", "rendered_w": 0, "rendered_h": 0,
                   "natural_w": 0, "natural_h": 0, "has_fallback": False,
                   "blank": False}],
      "shaders": [{"el": "CANVAS#gl", "kind": "webgl",
                   "errors": ["..."], "blank": False}],
      "text_samples": [{"el": "P.intro", "ratio": 4.2, "need": 4.5}],
      "content_column": {"left": 16, "right": 1424, "viewport": 1440},
      "stats": [{"el": "SPAN.stat", "value": "98%"}],
      "grounded_values": ["42", "98%"] | None,
      "page_errors": ["..."],
    }

Rules (D-P53-5):

  EMPTY-VISUAL     a visual that renders empty — an image with zero
                   natural size, a zero-area visual, a blank canvas or
                   chart region. FAIL (fixable). An image that failed
                   to load but shows a designed fallback is WARN
                   (gate item 9: a failed asset shows a designed
                   fallback).
  BROKEN-SHADER    a WebGL/canvas shader that errored, or a WebGL
                   context that could not be created. FAIL (fixable).
  CONTRAST-DROP    a text sample below its WCAG AA floor. FAIL
                   (fixable). A sample still above AA but dropped by
                   more than 1.0 against the 1440 baseline for the
                   same element is WARN — a real per-width drop.
  MISALIGNED-COLUMNS  the content column's left/right viewport insets
                   differ (gate item 9: equal left and right edges).
                   Over 2px: FAIL (fixable); 1–2px: WARN.
  PLACEHOLDER-TEXT visible placeholder copy (lorem, placeholder,
                   dummy, TBD/TODO, coming soon — the clarify pass's
                   set, judged on rendered text). FAIL (fixable).
  INVENTED-DATA    a rendered stat whose value is not in the supplied
                   ``grounded_values``. FAIL (fixable). With no
                   ground truth supplied the rule is recorded as
                   skipped in the report, never guessed.

``check_render(snapshots)`` returns a report dict with a per-width,
per-rule table, counts, the failing rules and the verdict. WARN never
gates the finish; FAIL does (see ``render_finish_gate``).
"""
from __future__ import annotations

import re

WIDTHS = (1440, 1024, 820, 768, 390)

RULES = (
    "EMPTY-VISUAL",
    "BROKEN-SHADER",
    "CONTRAST-DROP",
    "MISALIGNED-COLUMNS",
    "PLACEHOLDER-TEXT",
    "INVENTED-DATA",
    # P16-REF reflex tier (adapted idea-level from Nutlope/hallmark,
    # MIT; no code copied): machine-made tells that WARN and may be
    # overruled with a reason — they never gate the finish.
    "EYEBROW-OVERUSE",
    "ACCENT-WORD",
    "FAKE-FORM",
)

# PLACEHOLDER-TEXT: the clarify pass's set (scripts/review_passes.py),
# judged here on rendered text. TODO/TBD match only in all-caps (a
# "To-do" feature label is fine); "dummy" matches the word only.
PLACEHOLDER_RES = (
    re.compile(r"lorem ipsum", re.I),
    re.compile(r"\blorem\b", re.I),
    re.compile(r"\bplaceholder\b", re.I),
    re.compile(r"coming soon", re.I),
    re.compile(r"\bdummy\b", re.I),
    re.compile(r"\bTBD\b"),
    re.compile(r"\bTODO\b"),
)

# CONTRAST-DROP: a drop of more than this against the 1440 baseline for
# the same element is a WARN even when the sample still clears AA.
CONTRAST_DROP_WARN = 1.0

# MISALIGNED-COLUMNS: content-column inset drift over this many px is a
# FAIL; up to this many is a WARN (sub-pixel rounding is not a defect).
COLUMN_FAIL_PX = 2


def _finding(rule: str, width: int, severity: str, message: str,
             *, fixable: bool = True) -> dict:
    return {"rule": rule, "width": width, "severity": severity,
            "message": message, "fixable": fixable}


def check_empty_visual(snapshot: dict) -> list[dict]:
    """EMPTY-VISUAL: empty visuals, broken images, blank chart areas."""
    width = snapshot.get("width")
    out = []
    for visual in snapshot.get("visuals") or []:
        el = visual.get("el", "?")
        rendered = (visual.get("rendered_w") or 0) * (visual.get("rendered_h") or 0)
        natural = (visual.get("natural_w") or 0) * (visual.get("natural_h") or 0)
        if visual.get("blank"):
            out.append(_finding("EMPTY-VISUAL", width, "FAIL",
                                f"{el} renders blank (empty visual)"))
        elif rendered == 0:
            out.append(_finding("EMPTY-VISUAL", width, "FAIL",
                                f"{el} renders at zero size"))
        elif natural == 0:
            if visual.get("has_fallback"):
                out.append(_finding("EMPTY-VISUAL", width, "WARN",
                                    f"{el} failed to load but shows a "
                                    f"designed fallback", fixable=False))
            else:
                out.append(_finding("EMPTY-VISUAL", width, "FAIL",
                                    f"{el} failed to load (no image data, "
                                    f"no fallback)"))
    return out


def check_broken_shader(snapshot: dict) -> list[dict]:
    """BROKEN-SHADER: WebGL/canvas shader errors, failed GL contexts."""
    width = snapshot.get("width")
    out = []
    for shader in snapshot.get("shaders") or []:
        el = shader.get("el", "?")
        for err in shader.get("errors") or []:
            out.append(_finding("BROKEN-SHADER", width, "FAIL",
                                f"{el}: {str(err)[:200]}"))
        if shader.get("context_failed"):
            out.append(_finding("BROKEN-SHADER", width, "FAIL",
                                f"{el}: WebGL context could not be created"))
    return out


def check_contrast_drop(snapshot: dict, baseline: dict | None = None) -> list[dict]:
    """CONTRAST-DROP: below-AA samples (FAIL); drops vs the 1440 baseline
    that still clear AA (WARN). ``baseline`` maps element -> ratio at
    the widest width."""
    width = snapshot.get("width")
    out = []
    for sample in snapshot.get("text_samples") or []:
        el = sample.get("el", "?")
        ratio = sample.get("ratio")
        need = sample.get("need", 4.5)
        if ratio is None:
            continue
        if ratio < need:
            out.append(_finding("CONTRAST-DROP", width, "FAIL",
                                f"{el} contrast {ratio:.2f}:1 below "
                                f"{need}:1"))
        elif baseline and el in baseline:
            drop = baseline[el] - ratio
            if drop > CONTRAST_DROP_WARN:
                out.append(_finding("CONTRAST-DROP", width, "WARN",
                                    f"{el} contrast dropped {drop:.2f} "
                                    f"vs the 1440 render "
                                    f"({baseline[el]:.2f} -> {ratio:.2f}:1), "
                                    f"still above {need}:1",
                                    fixable=False))
    return out


def check_misaligned_columns(snapshot: dict) -> list[dict]:
    """MISALIGNED-COLUMNS: content-column left/right insets unequal
    (gate item 9: equal left and right edges)."""
    width = snapshot.get("width")
    column = snapshot.get("content_column") or {}
    viewport = column.get("viewport") or width or 0
    if not viewport:
        return []
    left = column.get("left")
    right = column.get("right")
    if left is None or right is None:
        return []
    left_inset = left
    right_inset = viewport - right
    drift = abs(left_inset - right_inset)
    if drift > COLUMN_FAIL_PX:
        return [_finding("MISALIGNED-COLUMNS", width, "FAIL",
                         f"content column insets unequal: left "
                         f"{left_inset}px vs right {right_inset}px "
                         f"(drift {drift}px)")]
    if drift > 0:
        return [_finding("MISALIGNED-COLUMNS", width, "WARN",
                         f"content column insets drift by {drift}px "
                         f"(left {left_inset}px, right {right_inset}px)",
                         fixable=False)]
    return []


def check_placeholder_text(snapshot: dict) -> list[dict]:
    """PLACEHOLDER-TEXT: placeholder / invented copy in visible text."""
    width = snapshot.get("width")
    text = snapshot.get("text") or ""
    out = []
    for pattern in PLACEHOLDER_RES:
        match = pattern.search(text)
        if match:
            out.append(_finding("PLACEHOLDER-TEXT", width, "FAIL",
                                f"placeholder copy in rendered text: "
                                f"{match.group(0)!r}"))
            break
    return out


def check_invented_data(snapshot: dict) -> list[dict]:
    """INVENTED-DATA: a rendered stat not in the supplied ground truth.

    With no ``grounded_values`` the rule cannot judge anything and
    returns no finding — the report records the skip instead (D-P53-5).
    """
    width = snapshot.get("width")
    grounded = snapshot.get("grounded_values")
    if grounded is None:
        return []
    grounded_set = {str(v).strip() for v in grounded}
    out = []
    for stat in snapshot.get("stats") or []:
        value = str(stat.get("value", "")).strip()
        if value and value not in grounded_set:
            out.append(_finding("INVENTED-DATA", width, "FAIL",
                                f"{stat.get('el', '?')} shows {value!r}, "
                                f"which is not in the source data"))
    return out


def check_eyebrow_overuse(snapshot: dict) -> list[dict]:
    """EYEBROW-OVERUSE (WARN): a tracked-caps label above most headings
    is a machine-made tell; one or two is a design choice."""
    headings = snapshot.get("headings") or []
    eyebrows = [h for h in headings if h.get("eyebrow_before")]
    if len(headings) >= 3 and len(eyebrows) >= 3 and len(eyebrows) * 2 >= len(headings):
        return [_finding(
            "EYEBROW-OVERUSE", snapshot.get("width"), "WARN",
            f"{len(eyebrows)} of {len(headings)} headings carry a small "
            "capitalised label above them — a generated-page tell; keep "
            "it only where it earns its place", fixable=False)]
    return []


def check_accent_word(snapshot: dict) -> list[dict]:
    """ACCENT-WORD (WARN): exactly one differently-coloured word in a
    headline, repeated across headings, reads as machine-made."""
    accented = [h for h in snapshot.get("headings") or []
                if h.get("accent_words") == 1]
    if len(accented) >= 2:
        return [_finding(
            "ACCENT-WORD", snapshot.get("width"), "WARN",
            f"{len(accented)} headlines colour exactly one word "
            "differently — a generated-page tell", fixable=False)]
    return []


def check_fake_form(snapshot: dict) -> list[dict]:
    """FAKE-FORM (WARN): a form with nowhere to send — no action and no
    submit handler — promises something it cannot do."""
    out = []
    for form in snapshot.get("forms") or []:
        if not form.get("has_action") and not form.get("has_handler"):
            out.append(_finding(
                "FAKE-FORM", snapshot.get("width"), "WARN",
                f"{form.get('el', 'FORM')} has no destination and no "
                "submit handling — it would swallow what the visitor "
                "types; wire it up or remove it", fixable=False))
    return out


_RULE_CHECKERS = {
    "EMPTY-VISUAL": lambda snap, _base: check_empty_visual(snap),
    "BROKEN-SHADER": lambda snap, _base: check_broken_shader(snap),
    "CONTRAST-DROP": check_contrast_drop,
    "MISALIGNED-COLUMNS": lambda snap, _base: check_misaligned_columns(snap),
    "PLACEHOLDER-TEXT": lambda snap, _base: check_placeholder_text(snap),
    "INVENTED-DATA": lambda snap, _base: check_invented_data(snap),
    "EYEBROW-OVERUSE": lambda snap, _base: check_eyebrow_overuse(snap),
    "ACCENT-WORD": lambda snap, _base: check_accent_word(snap),
    "FAKE-FORM": lambda snap, _base: check_fake_form(snap),
}


def check_render(snapshots: list[dict], *, label: str = "") -> dict:
    """Check rendered snapshots (one per width) and build the report.

    Returns a report dict: ``{label, widths, table, counts, verdict,
    failing_rules, skipped, findings}``. ``table`` lists per-width,
    per-rule PASS/WARN/FAIL. ``verdict`` is "passed" when no FAIL is
    present, else "failed". The finish gate (``render_finish_gate``)
    turns repeated "failed" verdicts into "not-converged".
    """
    ordered = sorted(snapshots, key=lambda s: -s.get("width", 0))
    baseline = {}
    if ordered:
        for sample in ordered[0].get("text_samples") or []:
            if sample.get("ratio") is not None:
                baseline[sample.get("el", "?")] = sample["ratio"]
    findings: list[dict] = []
    for snap in ordered:
        for rule in RULES:
            findings.extend(_RULE_CHECKERS[rule](snap, baseline))
    table = []
    for snap in ordered:
        width = snap.get("width")
        for rule in RULES:
            rule_findings = [f for f in findings
                             if f["width"] == width and f["rule"] == rule]
            if any(f["severity"] == "FAIL" for f in rule_findings):
                status = "FAIL"
            elif rule_findings:
                status = "WARN"
            else:
                status = "PASS"
            table.append({"rule": rule, "width": width, "status": status,
                          "findings": [f["message"] for f in rule_findings]})
    counts = {"PASS": sum(1 for row in table if row["status"] == "PASS"),
              "WARN": sum(1 for row in table if row["status"] == "WARN"),
              "FAIL": sum(1 for row in table if row["status"] == "FAIL")}
    skipped = []
    if any((snap.get("grounded_values") is None) for snap in ordered):
        skipped.append("INVENTED-DATA — no source data supplied, "
                       "cannot verify stats against ground truth")
    failing_rules = sorted({f["rule"] for f in findings if f["severity"] == "FAIL"})
    return {"label": label,
            "widths": [snap.get("width") for snap in ordered],
            "table": table,
            "counts": counts,
            "verdict": "failed" if counts["FAIL"] else "passed",
            "failing_rules": failing_rules,
            "skipped": skipped,
            "findings": findings}


def format_report_text(report: dict) -> str:
    """One-line-per-row text rendering of a report (CLI / probe output)."""
    lines = [f"Render check: {report.get('label') or 'generated HTML'} "
             f"— {report['verdict'].upper()} "
             f"({report['counts']['PASS']} PASS, "
             f"{report['counts']['WARN']} WARN, "
             f"{report['counts']['FAIL']} FAIL)"]
    for row in report["table"]:
        detail = (" — " + "; ".join(row["findings"])) if row["findings"] else ""
        lines.append(f"  {row['status']:4} {row['rule']:18} "
                     f"{row['width']}px{detail}")
    for note in report.get("skipped") or []:
        lines.append(f"  SKIP {note}")
    return "\n".join(lines)
