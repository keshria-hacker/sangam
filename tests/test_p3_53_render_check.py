"""Phase 3 P3-53 — render checker + finish gate (#29 taste-skill).

Covers: the checker reports FAIL on a planted violation at each width
(empty visual, contrast drop, placeholder text, invented data) and
PASS on a clean page; the gate holds the finish while a fixable FAIL
remains and releases when clean; after 3 rounds with an unfixable FAIL
it reports "not converged" (never passes silently); the report lists
per-width, per-rule results.

Non-vacuity: every rule test asserts a planted violation fires AND the
matching clean input stays silent — a checker that returned nothing
would fail the planted half, and one that flagged everything would
fail the clean half. The gate tests assert both the hold and the
release, so a gate that always passed or always held would fail.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.render_check import (  # noqa: E402
    WIDTHS,
    check_render,
    format_report_text,
)
from backend.render_finish_gate import (  # noqa: E402
    MAX_ROUNDS,
    finish_generated_html,
    run_render_finish_gate,
)


def _clean_snapshot(width, **overrides):
    snap = {
        "width": width,
        "text": "Quarterly report. Revenue grew steadily this year.",
        "visuals": [{"el": "IMG.hero", "rendered_w": 640, "rendered_h": 360,
                     "natural_w": 640, "natural_h": 360,
                     "has_fallback": False, "blank": False}],
        "shaders": [{"el": "CANVAS#gl", "kind": "webgl", "errors": [],
                     "context_failed": False, "blank": False}],
        "text_samples": [{"el": "P.intro", "ratio": 7.2, "need": 4.5}],
        "content_column": {"left": 16, "right": width - 16, "viewport": width},
        "stats": [{"el": "SPAN.stat", "value": "42"}],
        "grounded_values": ["42"],
        "page_errors": [],
    }
    snap.update(overrides)
    return snap


def _snapshots(**overrides):
    return [_clean_snapshot(w, **overrides) for w in WIDTHS]


def _planted(**overrides):
    """One planted violation, applied at every width (the checker must
    fire at each width, not just desktop)."""
    return [_clean_snapshot(w, **overrides) for w in WIDTHS]


def test_clean_page_passes_every_rule_at_every_width():
    report = check_render(_snapshots(), label="clean")
    assert report["verdict"] == "passed"
    assert report["counts"] == {"PASS": 45, "WARN": 0, "FAIL": 0}  # P16-REF: 9 rules
    assert report["failing_rules"] == []
    assert len(report["table"]) == 45  # 9 rules x 5 widths (P16-REF +3 reflex)
    assert {(row["rule"], row["width"]) for row in report["table"]} == {
        (rule, width) for rule in
        ("EMPTY-VISUAL", "BROKEN-SHADER", "CONTRAST-DROP",
         "MISALIGNED-COLUMNS", "PLACEHOLDER-TEXT", "INVENTED-DATA",
         "EYEBROW-OVERUSE", "ACCENT-WORD", "FAKE-FORM")  # P16-REF reflex
        for width in WIDTHS}
    text = format_report_text(report)
    assert "PASSED" in text and "45 PASS" in text


def test_empty_visual_fails_at_each_width():
    report = check_render(_planted(visuals=[
        {"el": "IMG.hero", "rendered_w": 640, "rendered_h": 360,
         "natural_w": 0, "natural_h": 0, "has_fallback": False,
         "blank": False}]))
    assert report["verdict"] == "failed"
    assert report["failing_rules"] == ["EMPTY-VISUAL"]
    assert report["counts"]["FAIL"] == 5
    for row in report["table"]:
        if row["rule"] == "EMPTY-VISUAL":
            assert row["status"] == "FAIL"
            assert "failed to load" in row["findings"][0]
        else:
            assert row["status"] == "PASS"


def test_blank_canvas_and_zero_size_visual_fail():
    report = check_render(_planted(visuals=[
        {"el": "CANVAS#chart", "rendered_w": 600, "rendered_h": 300,
         "natural_w": 0, "natural_h": 0, "has_fallback": False,
         "blank": True},
        {"el": "DIV.figure", "rendered_w": 0, "rendered_h": 0,
         "natural_w": 0, "natural_h": 0, "has_fallback": False,
         "blank": False}]))
    assert report["counts"]["FAIL"] == 5
    assert report["failing_rules"] == ["EMPTY-VISUAL"]


def test_failed_image_with_designed_fallback_is_warn_not_fail():
    report = check_render(_planted(visuals=[
        {"el": "IMG.hero", "rendered_w": 640, "rendered_h": 360,
         "natural_w": 0, "natural_h": 0, "has_fallback": True,
         "blank": False}]))
    assert report["verdict"] == "passed"
    assert report["counts"] == {"PASS": 40, "WARN": 5, "FAIL": 0}


def test_broken_shader_fails_at_each_width():
    report = check_render(_planted(shaders=[
        {"el": "CANVAS#gl", "kind": "webgl",
         "errors": ["ERROR: 0:3: 'foo' : syntax error"],
         "context_failed": False, "blank": False}]))
    assert report["verdict"] == "failed"
    assert report["failing_rules"] == ["BROKEN-SHADER"]
    assert report["counts"]["FAIL"] == 5


def test_failed_webgl_context_fails():
    report = check_render(_planted(shaders=[
        {"el": "CANVAS#gl", "kind": "webgl", "errors": [],
         "context_failed": True, "blank": False}]))
    assert report["failing_rules"] == ["BROKEN-SHADER"]


def test_contrast_drop_below_aa_fails_at_each_width():
    report = check_render(_planted(text_samples=[
        {"el": "P.intro", "ratio": 2.1, "need": 4.5}]))
    assert report["verdict"] == "failed"
    assert report["failing_rules"] == ["CONTRAST-DROP"]
    assert report["counts"]["FAIL"] == 5


def test_contrast_drop_vs_desktop_baseline_is_warn_not_fail():
    # 1440 renders at 7.2:1; the narrow widths render the same element
    # at 5.5:1 — still above AA, but a real per-width drop.
    snapshots = [_clean_snapshot(w) for w in WIDTHS]
    for snap in snapshots[1:]:
        snap["text_samples"] = [{"el": "P.intro", "ratio": 5.5, "need": 4.5}]
    report = check_render(snapshots)
    assert report["verdict"] == "passed"
    assert report["counts"]["WARN"] == 4
    assert report["counts"]["FAIL"] == 0


def test_misaligned_columns_fail_over_two_px():
    report = check_render(_planted(content_column={
        "left": 16, "right": 1400, "viewport": 1440}))
    assert report["failing_rules"] == ["MISALIGNED-COLUMNS"]
    assert report["counts"]["FAIL"] == 5


def test_misaligned_columns_one_px_is_warn_not_fail():
    report = check_render(_planted(content_column={
        "left": 16, "right": 1423, "viewport": 1440}))
    assert report["verdict"] == "passed"
    assert report["counts"]["WARN"] == 5


def test_placeholder_text_fails_at_each_width():
    for planted in ("Lorem ipsum dolor sit amet.",
                    "This section is a placeholder for now.",
                    "Coming soon: the full report.",
                    "TODO: fill in the numbers."):
        report = check_render(_planted(text=planted))
        assert report["verdict"] == "failed", planted
        assert report["failing_rules"] == ["PLACEHOLDER-TEXT"]
        assert report["counts"]["FAIL"] == 5


def test_invented_data_fails_when_stat_not_in_source_data():
    report = check_render(_planted(stats=[
        {"el": "SPAN.stat", "value": "98%"}]))
    assert report["verdict"] == "failed"
    assert report["failing_rules"] == ["INVENTED-DATA"]
    assert report["counts"]["FAIL"] == 5


def test_invented_data_skipped_without_ground_truth():
    snapshots = [_clean_snapshot(w, grounded_values=None) for w in WIDTHS]
    report = check_render(snapshots)
    assert report["verdict"] == "passed"
    assert report["failing_rules"] == []
    assert report["skipped"] == [
        "INVENTED-DATA — no source data supplied, "
        "cannot verify stats against ground truth"]


def test_gate_releases_when_clean():
    def render(html, width):
        return _clean_snapshot(width)

    outcome = finish_generated_html("<p>clean</p>", render=render,
                                    label="clean")
    assert outcome["done"] is True
    assert outcome["verdict"] == "passed"
    assert outcome["rounds"] == 1
    assert outcome["failing_rules"] == []
    assert outcome["html"] == "<p>clean</p>"


def test_gate_holds_while_fixable_fail_remains_then_releases():
    calls = {"n": 0}

    def render(html, width):
        # The placeholder is present until the fixer removes it.
        text = ("Lorem ipsum." if "lorem" in html.lower()
                else "Quarterly report.")
        return _clean_snapshot(width, text=text)

    def fix(html, findings):
        calls["n"] += 1
        return html.replace("Lorem ipsum.", "Quarterly report.")

    outcome = finish_generated_html("<p>Lorem ipsum.</p>", render=render,
                                    fix=fix, label="fixable")
    assert outcome["done"] is True
    assert outcome["verdict"] == "passed"
    assert outcome["rounds"] == 2
    assert calls["n"] == 1
    assert "Lorem" not in outcome["html"]


def test_gate_reports_not_converged_after_three_rounds():
    def render(html, width):
        return _clean_snapshot(width, text="Lorem ipsum dolor.")

    def fix(html, findings):
        return html  # fixer cannot fix: returns the HTML unchanged

    outcome = finish_generated_html("<p>Lorem ipsum dolor.</p>",
                                    render=render, fix=fix, label="stuck")
    assert outcome["done"] is False
    assert outcome["verdict"] == "not-converged"
    assert outcome["rounds"] <= MAX_ROUNDS
    assert outcome["failing_rules"] == ["PLACEHOLDER-TEXT"]
    assert "no progress" in outcome["reason"]


def test_gate_never_passes_silently_without_a_fixer():
    def render(html, width):
        return _clean_snapshot(width, text="Lorem ipsum dolor.")

    outcome = finish_generated_html("<p>Lorem ipsum dolor.</p>",
                                    render=render, label="no-fixer")
    assert outcome["done"] is False
    assert outcome["verdict"] == "not-converged"
    assert outcome["rounds"] == 1
    assert "no fixer" in outcome["reason"]
    assert outcome["failing_rules"] == ["PLACEHOLDER-TEXT"]


def test_gate_cap_is_three_rounds():
    """A fixer that claims progress but never fixes must stop at 3 —
    the cap is hard (D-P53-2)."""
    rounds_seen = []

    def check():
        rounds_seen.append(1)
        return check_render(_planted(text="Lorem ipsum dolor."),
                            label="cap")

    def fix(findings):
        return True  # claims progress every round, fixes nothing

    outcome = run_render_finish_gate(check, fix, max_rounds=MAX_ROUNDS)
    assert outcome["verdict"] == "not-converged"
    assert outcome["rounds"] == MAX_ROUNDS == 3
    assert len(rounds_seen) == 3
    assert "3 rounds" in outcome["reason"]


def test_gate_unfixable_fail_ends_without_calling_fixer():
    calls = {"n": 0}

    def check():
        report = check_render(_planted(visuals=[
            {"el": "IMG.hero", "rendered_w": 640, "rendered_h": 360,
             "natural_w": 0, "natural_h": 0, "has_fallback": True,
             "blank": False}]))
        # A WARN-only report passes; force an unfixable FAIL by hand:
        # a broken shader the fixer cannot repair (fixable=False).
        report["findings"] = [{
            "rule": "BROKEN-SHADER", "width": 1440, "severity": "FAIL",
            "message": "CANVAS#gl: context lost", "fixable": False}]
        report["verdict"] = "failed"
        report["failing_rules"] = ["BROKEN-SHADER"]
        report["counts"] = {"PASS": 29, "WARN": 0, "FAIL": 1}
        return report

    def fix(findings):
        calls["n"] += 1
        return True

    outcome = run_render_finish_gate(check, fix)
    assert outcome["verdict"] == "not-converged"
    assert outcome["rounds"] == 1
    assert calls["n"] == 0
    assert "unfixable" in outcome["reason"]


def test_render_checker_is_not_a_parallel_slop_checker():
    """D-P53-1 boundary: rendered rules live here, static rules stay in
    design-slop-check.py — this module must not re-implement them."""
    text = (_ROOT / "mainfiles/backend/render_check.py").read_text(encoding="utf-8")
    assert "SLOP-0" not in text  # no static slop rule re-implemented
    assert "hardcoded colour" not in text
    assert "import playwright" not in text
    gate = (_ROOT / "mainfiles/backend/render_finish_gate.py").read_text(encoding="utf-8")
    assert "import playwright" not in gate
