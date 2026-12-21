"""Tests for the deterministic design-slop checker (batch 10, D-STAB10-4).

The checker is scripts/design-slop-check.py (stdlib only, reimplemented
from the rule-catalogue shape of pbakaus/impeccable — see
docs/planning/ADAPTED_CODE_REGISTER.md row A7). Each rule is exercised on
a small fixture file (positive + negative) through the checker's real
file-taking API, and the checker is run as a subprocess over the real
tree to prove it is clean there. Non-vacuity is proven outside this file,
on the stashed baseline (see the batch record in docs/planning/RESUME.md):
the checker must exit 2 with SLOP-03/04/05 findings there.
"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts/design-slop-check.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("design_slop_check", CHECKER)
    module = importlib.util.module_from_spec(spec)
    # @dataclass resolves `int | None` annotations via sys.modules, so the
    # module must be registered before exec_module runs.
    sys.modules["design_slop_check"] = module
    spec.loader.exec_module(module)
    return module


CHECK = _load_checker()


def _rules(findings):
    return [(f.rule, f.severity) for f in findings]


def _css_findings(tmp_path, text):
    path = tmp_path / "style.css"
    path.write_text(text, encoding="utf-8")
    findings = []
    CHECK.check_css(path, findings)
    return findings


def _js_findings(tmp_path, text, name="x.js"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    findings = []
    CHECK.check_js_file(path, findings)
    return findings


def test_slop01_flags_hardcoded_colour_and_ignores_tokens(tmp_path):
    flagged = _css_findings(tmp_path, ".x{color:#fff;}\n")
    assert ("SLOP-01", "FAIL") in _rules(flagged)
    assert _css_findings(tmp_path, ".x{color:var(--text-primary);}\n") == []
    # Token definitions are never usages.
    assert _css_findings(tmp_path, "--danger:#fce8e6;\n") == []
    # Black scrims over images are theme-independent by definition.
    assert _css_findings(tmp_path, ".x{background:rgba(0,0,0,.5);}\n") == []


def test_slop02_flags_hardcoded_spacing_and_ignores_tokens_and_resets(tmp_path):
    flagged = _css_findings(
        tmp_path, ".x{padding:12px; margin:8px; gap:6px; font-size:13px;}\n")
    assert _rules(flagged).count(("SLOP-02", "FAIL")) == 4
    assert _css_findings(
        tmp_path, ".x{padding:var(--space-4); margin:0; gap:var(--space-2);}\n") == []


def test_slop03_flags_untokenised_radius_and_allows_tokens_and_hairlines(tmp_path):
    flagged = _css_findings(tmp_path, ".x{border-radius:9px;}\n")
    assert ("SLOP-03", "FAIL") in _rules(flagged)
    header = ":root{--radius-10:10px;}\n"
    for ok in (header + ".x{border-radius:var(--radius-10);}\n",
               header + ".x{border-radius:10px;}\n",  # 10px is a token value
               ".x{border-radius:2px;}\n",   # hairline
               ".x{border-radius:50%;}\n"):
        assert _css_findings(tmp_path, ok) == [], ok


def test_slop04_flags_static_inline_style_and_ignores_data_values(tmp_path):
    flagged = _js_findings(tmp_path, 'el.innerHTML = `<input style="width:60px">`;')
    assert ("SLOP-04", "FAIL") in _rules(flagged)
    flagged = _js_findings(tmp_path, 'el.innerHTML = `<span style="color:${info.color}">`;')
    assert ("SLOP-04", "FAIL") not in _rules(flagged)
    flagged = _js_findings(tmp_path, 'el.innerHTML = `<div style="width:${pct}%">`;')
    assert ("SLOP-04", "FAIL") not in _rules(flagged)


def test_slop05_flags_style_display_assignment(tmp_path):
    flagged = _js_findings(tmp_path, "sendBtn.style.display = 'none';")
    assert ("SLOP-05", "FAIL") in _rules(flagged)
    flagged = _js_findings(tmp_path, "sendBtn.classList.add('hidden');")
    assert ("SLOP-05", "FAIL") not in _rules(flagged)


def test_slop06_flags_purple_to_blue_gradient_by_hue(tmp_path):
    flagged = _css_findings(
        tmp_path, ".x{background:linear-gradient(90deg,#7c3aed,#2563eb);}\n")
    assert ("SLOP-06", "FAIL") in _rules(flagged)
    assert _css_findings(
        tmp_path,
        ".x{background:linear-gradient(90deg,var(--accent),var(--surface-raised));}\n") == []


def _run_tree(tmp_path, css):
    """Minimal repo tree for CHECK.run: css + empty js dir + empty html."""
    (tmp_path / "mainfiles/frontend/css").mkdir(parents=True, exist_ok=True)
    (tmp_path / "mainfiles/frontend/css/style.css").write_text(css, encoding="utf-8")
    (tmp_path / "mainfiles/frontend/css/surfaces.css").write_text("", encoding="utf-8")
    (tmp_path / "mainfiles/frontend/js").mkdir(parents=True, exist_ok=True)
    (tmp_path / "mainfiles/frontend/index.html").write_text("<html></html>\n", encoding="utf-8")
    return CHECK.run(tmp_path)


def test_slop07_warns_when_both_card_radii_are_used(tmp_path):
    css = (":root{--radius-10:10px; --radius-12:12px;}\n"
           ".a{border-radius:var(--radius-10);}\n"
           ".b{border-radius:var(--radius-12);}\n")
    fails, warns, stale, error = _run_tree(tmp_path, css)
    assert error is None
    assert ("SLOP-07", "WARN") in _rules(warns)
    fails, warns, stale, error = _run_tree(
        tmp_path, ":root{--radius-10:10px;}\n.a{border-radius:var(--radius-10);}\n")
    assert ("SLOP-07", "WARN") not in _rules(warns)


def test_stale_waiver_is_an_error():
    stale = [CHECK.Waiver("SLOP-03", "style.css", "border-radius:12345px", "no such radius")]
    kept, stale_out = CHECK.apply_waivers([], stale)
    assert kept == []
    assert stale_out == stale


def test_waiver_count_is_capped():
    waivers = CHECK.load_waivers(ROOT)
    assert 1 <= len(waivers) <= 15, f"{len(waivers)} waivers (cap 15, D-STAB10-4)"
    for w in waivers:
        assert w.reason, f"waiver {w.rule} {w.match} has no reason"


def test_checker_is_clean_on_the_fixed_tree():
    proc = subprocess.run([sys.executable, str(CHECKER)], cwd=ROOT,
                          capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "0 FAIL" in proc.stdout


def test_checker_json_output_parses():
    proc = subprocess.run([sys.executable, str(CHECKER), "--json"], cwd=ROOT,
                          capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(proc.stdout)
    assert data["findings"] is not None
    assert all(f["severity"] != "FAIL" for f in data["findings"])
    # The one documented WARN (deliberate 10px/12px card-radius split).
    assert [f["rule"] for f in data["findings"]] == ["SLOP-07"]
