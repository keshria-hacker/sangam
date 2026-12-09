"""Polish-round pins (Phase B, D-POL-0b/D-POL-1/D-POL-0c).

Non-vacuity: every test here fails on the pristine base worktree
(c485ab73) — no `.btn` rule, no base input rule, no SLOP-08/SLOP-09,
no diagram style pass, no 3-round cap in the gate doc. Proven by
stashing the batch and re-running (see the batch record).
"""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "mainfiles/frontend/css/style.css"
GATE_DOC = ROOT / "docs/planning/UI_FINISH_GATE.md"
SLOP = ROOT / "scripts/design-slop-check.py"


def _load_slop():
    spec = importlib.util.spec_from_file_location("design_slop_check", SLOP)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["design_slop_check"] = mod  # dataclasses needs the module registered
    spec.loader.exec_module(mod)
    return mod


def test_btn_base_rule_exists():
    """D-POL-1 (R-01): plain .btn has a CSS rule (19 usages)."""
    text = CSS.read_text()
    assert ".btn{" in text
    assert "background:var(--bg-elevated-2)" in text


def test_base_input_rule_themed():
    """D-POL-1 (R-06/R-07/R-30): the base input/select/textarea rule
    gives unclassed controls the themed background and border."""
    text = CSS.read_text()
    # The standalone base rule (not a component rule that happens to share
    # the same declarations): input,select,textarea{ ... themed ... }.
    assert "input,select,textarea{\n  background:var(--input-bg); border:1px solid var(--border-soft);" in text


def test_new_chat_btn_single_definition():
    """D-POL-18 (R-49): exactly one .new-chat-btn block definition."""
    import re
    text = CSS.read_text()
    # One base definition; the mobile hide (.sidebar .new-chat-btn) is a
    # media-query visibility rule, not a second definition.
    assert len(re.findall(r"^\.new-chat-btn\{", text, re.M)) == 1


def test_slop08_gradient_text_fails(tmp_path):
    """D-POL-0b: background-clip:text is a SLOP-08 FAIL."""
    mod = _load_slop()
    css = tmp_path / "style.css"
    css.write_text(".x{background:linear-gradient(red, blue); background-clip:text;}\n")
    findings = []
    mod.check_css(css, findings)
    assert any(f.rule == "SLOP-08" for f in findings)


def test_slop09_diagram_shadow_fails(tmp_path):
    """D-POL-0b: a shadow literal in a diagram renderer is SLOP-09."""
    mod = _load_slop()
    diag = tmp_path / "diagrams.js"
    diag.write_text("node.style = { 'box-shadow': '0 2px 4px #000' };\n")
    findings = []
    mod.DIAGRAM_FILES = (diag,)
    mod.check_diagram_style(tmp_path, findings)
    assert any(f.rule == "SLOP-09" for f in findings)


def test_diagram_verify_layout_style_pass():
    """D-POL-0b (P-08): verify_layout flags shadow/gradient/glow style."""
    sys.path.insert(0, str(ROOT / "mainfiles/backend"))
    from diagram_ir import verify_layout
    nodes = [{"id": "a", "x": 0, "y": 0, "w": 120, "h": 48, "label": "A",
              "style": {"shadow": True}}]
    codes = [f["code"] for f in verify_layout(nodes)]
    assert "style" in codes
    clean = [{"id": "a", "x": 0, "y": 0, "w": 120, "h": 48, "label": "A"}]
    assert verify_layout(clean) == []


def test_finish_gate_round_cap():
    """D-POL-0c: the gate doc adopts the max-3-rounds cap + items 9-10."""
    text = GATE_DOC.read_text()
    assert "at most **3 rounds**" in text
    assert "Rendered polish check" in text
    assert "Tinted-surface contrast" in text
