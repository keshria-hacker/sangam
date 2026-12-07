"""Tests for the deterministic design-slop checker (batch 10, D-STAB10-4).

The checker is scripts/design-slop-check.py (stdlib only, reimplemented
from the rule-catalogue shape of pbakaus/impeccable — see
docs/planning/ADAPTED_CODE_REGISTER.md row A7). Each rule is exercised on
a small fixture snippet (positive + negative), and the checker is run as a
subprocess over the real tree to prove it is clean there. Non-vacuity is
proven outside this file, on the stashed baseline (see the batch record in
docs/planning/RESUME.md): the checker must exit 2 with SLOP-03/04/05
findings there.
"""
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts/design-slop-check.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("design_slop_check", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHECK = _load_checker()
# The tokenised radius steps (D-STAB10-3): 4/10/12/pill plus the curated scale.
RADIUS_TOKENS = {4, 6, 8, 10, 12, 14, 20, 26, 999}


def _rules(findings):
    return [(f.rule, f.severity) for f in findings]


def test_slop01_flags_hardcoded_colour_and_ignores_tokens():
    flagged = CHECK.check_css_text(".x{color:#fff;}\n", "style.css", RADIUS_TOKENS)
    assert ("SLOP-01", "FAIL") in _rules(flagged)
    assert CHECK.check_css_text(".x{color:var(--text-primary);}\n", "style.css", RADIUS_TOKENS) == []
    # Token definitions are never usages.
    assert CHECK.check_css_text("--danger:#fce8e6;\n", "style.css", RADIUS_TOKENS) == []
    # Black scrims over images are theme-independent by definition.
    assert CHECK.check_css_text(".x{background:rgba(0,0,0,.5);}\n", "style.css", RADIUS_TOKENS) == []


def test_slop02_flags_hardcoded_spacing_and_ignores_tokens_and_resets():
    flagged = CHECK.check_css_text(".x{padding:12px; margin:8px; gap:6px; font-size:13px;}\n",
                                   "style.css", RADIUS_TOKENS)
    assert _rules(flagged).count(("SLOP-02", "FAIL")) == 4
    assert CHECK.check_css_text(".x{padding:var(--space-4); margin:0; gap:var(--space-2);}\n",
                                "style.css", RADIUS_TOKENS) == []


def test_slop03_flags_untokenised_radius_and_allows_tokens_and_hairlines():
    flagged = CHECK.check_css_text(".x{border-radius:9px;}\n", "style.css", RADIUS_TOKENS)
    assert ("SLOP-03", "FAIL") in _rules(flagged)
    for ok in (".x{border-radius:var(--radius-10);}\n",
               ".x{border-radius:10px;}\n",  # 10px is a token value
               ".x{border-radius:2px;}\n",   # hairline
               ".x{border-radius:50%;}\n"):
        assert CHECK.check_css_text(ok, "style.css", RADIUS_TOKENS) == [], ok


def test_slop04_flags_static_inline_style_and_ignores_data_values():
    flagged = CHECK.check_js_text('el.innerHTML = `<input style="width:60px">`;', "x.js")
    assert ("SLOP-04", "FAIL") in _rules(flagged)
    flagged = CHECK.check_js_text('el.innerHTML = `<span style="color:${info.color}">`;', "x.js")
    assert ("SLOP-04", "FAIL") not in _rules(flagged)
    flagged = CHECK.check_js_text('el.innerHTML = `<div style="width:${pct}%">`;', "x.js")
    assert ("SLOP-04", "FAIL") not in _rules(flagged)


def test_slop05_flags_style_display_assignment():
    flagged = CHECK.check_js_text("sendBtn.style.display = 'none';", "chat.js")
    assert ("SLOP-05", "FAIL") in _rules(flagged)
    flagged = CHECK.check_js_text("sendBtn.classList.add('hidden');", "chat.js")
    assert ("SLOP-05", "FAIL") not in _rules(flagged)


def test_slop06_flags_purple_to_blue_gradient_by_hue():
    flagged = CHECK.check_css_text(".x{background:linear-gradient(90deg,#7c3aed,#2563eb);}\n",
                                   "style.css", RADIUS_TOKENS)
    assert ("SLOP-06", "FAIL") in _rules(flagged)
    assert CHECK.check_css_text(
        ".x{background:linear-gradient(90deg,var(--accent),var(--surface-raised));}\n",
        "style.css", RADIUS_TOKENS) == []


def test_slop07_warns_when_both_card_radii_are_used():
    css = (".a{border-radius:var(--radius-10);}\n"
           ".b{border-radius:var(--radius-12);}\n")
    flagged = CHECK.check_css_text(css, "style.css", RADIUS_TOKENS)
    assert ("SLOP-07", "WARN") in _rules(flagged)
    assert CHECK.check_css_text(".a{border-radius:var(--radius-10);}\n",
                                "style.css", RADIUS_TOKENS) == []


def test_stale_waiver_is_an_error():
    stale = [CHECK.Waiver("SLOP-03", "style.css", "border-radius:12345px", "no such radius")]
    kept, stale_out = CHECK.apply_waivers([], stale)
    assert kept == []
    assert stale_out == stale


def test_waiver_count_is_capped():
    waivers = CHECK.load_waivers(ROOT / "scripts/design-slop-waivers.json")
    assert 1 <= len(waivers) <= 15, f"{len(waivers)} waivers (cap 15, D-STAB10-4)"
    for w in waivers:
        assert w.reason, f"waiver {w.rule} {w.match} has no reason"


def test_checker_is_clean_on_the_fixed_tree():
    proc = subprocess.run([sys.executable, str(CHECKER)], cwd=ROOT,
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "0 FAIL" in proc.stdout


def test_checker_json_output_parses():
    import json
    proc = subprocess.run([sys.executable, str(CHECKER), "--json"], cwd=ROOT,
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(proc.stdout)
    assert data["fails"] == []
    assert data["stale_waivers"] == []
