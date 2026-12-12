"""P9-FUNC: dead controls found by the everything-functional sweep.

1. settings_store migrated formality/expertise from /user/preferences,
   an endpoint removed in Phase 8 B3 — the call 404s (silently caught)
   whenever a legacy settings blob exists, and the values never migrate.
2. The "Show input selections" toggle gated nothing: its CSS targeted
   .tool-selection-chips / [data-input-selections], which exist nowhere
   in the frontend. It now targets the real composer tool-selection
   panel (.model-tool-selection).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _frontend_text() -> str:
    parts = []
    for path in sorted(FE.rglob("*")):
        if path.suffix in {".js", ".html"} and "vendor" not in path.parts:
            parts.append(path.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(parts)


def test_no_frontend_call_to_removed_user_preferences_endpoint():
    text = _frontend_text()
    assert "/user/preferences" not in text


def test_show_input_selections_css_targets_real_composer_element():
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    rules = [line for line in css.splitlines() if "data-pref-show-input-selections" in line]
    assert rules, "showInputSelections has no CSS gate at all"
    frontend = _frontend_text()
    for rule in rules:
        # Every class the gate hides must exist in JS/HTML, otherwise the
        # toggle flips a setting that changes nothing on screen.
        for cls in re.findall(r"\.([a-zA-Z][\w-]*)", rule.split("{")[0]):
            if cls in {"composer"}:
                continue
            assert cls in frontend, f"dead selector class .{cls} in: {rule.strip()}"
    assert any("model-tool-selection" in rule for rule in rules)


def test_feature_toggle_failure_reverts_the_switch():
    """A failed feature toggle must not leave the switch showing the new
    state while the backend kept the old one (fake state)."""
    text = (FE / "js" / "features" / "settings" / "sections.js").read_text(encoding="utf-8")
    handler = text[text.index("renderFeatureTogglesSection"):]
    catch = handler[handler.index("} catch (err) {"):]
    catch = catch[: catch.index("} finally {")]
    assert "btn.checked = !want" in catch


def test_every_data_pref_css_gate_targets_existing_markup():
    """All body[data-pref-*] gates must reference classes that exist."""
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    frontend = _frontend_text()
    dead = []
    for line in css.splitlines():
        if "data-pref-" not in line or "{" not in line:
            continue
        selector = line.split("{")[0]
        for cls in re.findall(r"\.([a-zA-Z][\w-]*)", selector):
            if cls not in frontend and cls not in css.split(selector)[0][-2000:]:
                # class defined only in CSS but never rendered = dead gate
                if cls not in frontend:
                    dead.append((cls, line.strip()[:110]))
    assert not dead, f"data-pref gates target unrendered classes: {dead}"
