"""P8-UI-2 inside-tab surface composition pins.

Static source pins (no browser): the shared surface layer exists and is
wired only into non-chat tool containers, prose collapses behind a real
Show-details toggle without deleting text, one primary per panel,
duplicate destination subtitle removed, designed empty/loading states,
panel system extended to every section family, mobile task-first rules.
Behaviour is proven by the Chromium probe in the batch evidence.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
JS = FE / "js"


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_surface_layer_wired_non_chat_only():
    surface = _read("shared/surface.js")
    assert "export function enhanceSurface" in surface
    assert "export function observeSurface" in surface
    assert "MutationObserver" in surface
    tabs = _read("features/tabs/tabs.js")
    assert "observeSurface" in tabs
    # Chat and attachment internals untouched.
    assert "tab.tool !== CHAT_WORKSPACE && !tab.attachment" in tabs


def test_prose_collapses_behind_show_details_keeping_text():
    surface = _read("shared/surface.js")
    assert "PROSE_LIMIT = 180" in surface
    assert "'Show details'" in surface and "'Hide details'" in surface
    assert "aria-expanded" in surface and "aria-controls" in surface
    # Dynamic status lines and interactive hints are never rewritten.
    assert "el.id" in surface and "aria-live" in surface
    assert "details, dialog, label" in surface


def test_one_primary_per_panel_rules():
    surface = _read("shared/surface.js")
    assert "function fixHierarchy" in surface
    assert "candidates.length === 1" in surface  # repeated row actions never promote
    assert "group.length > 2" in surface  # same-label primaries quieted
    assert "NEVER_MAIN" in surface  # destructive actions never become primary


def test_duplicate_titles_removed():
    tabs = _read("features/tabs/tabs.js")
    # Destination subtitle no longer rendered (desc stays in picker/palette).
    assert "subtitleText" not in tabs
    # P23-UI-COMPACT removed the duplicate title bar (and its subtitle
    # element) outright; P24 milestone re-base: no subtitle at all.
    assert "subtitle" not in tabs
    surface = _read("shared/surface.js")
    assert "sg-dup-title" in surface
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    # Visually hidden, not display:none — still in the accessibility tree.
    dup = css.split(".sg-dup-title{")[1].split("}")[0]
    assert "display:none" not in dup and "clip:rect" in dup


def test_empty_and_loading_states_designed():
    surface = _read("shared/surface.js")
    assert "sg-empty-designed" in surface
    assert "sg-empty-action" in surface  # filling action in place, no dead end
    assert "sg-skeleton-line" in surface  # loading text becomes skeleton
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    assert ".sg-empty-designed{" in css
    assert "prefers-reduced-motion" in css


def test_panel_system_and_mobile_rules():
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    block = css.split("P8-UI-2 inside-tab perfection")[1].split("/* ----------")[0]  # P10-UI: bound to its section
    for family in (".sp-custom-section", ".routes-section", ".diagrams-section",
                   ".motion-section", ".email-panel"):
        assert family in block, family
    assert "var(--panel-bg)" in block and "var(--panel-radius)" in block
    # No AI-slop tells in the new block.
    for tell in ("linear-gradient", "backdrop-filter", "box-shadow:0 0"):
        assert tell not in block, tell
    # Mobile: tab strip scrolls instead of wrapping, primary full-width.
    assert "flex-wrap:nowrap; overflow-x:auto" in block
    assert ".sg-panel-actions .btn-primary{flex:1 1 100%" in block
    # Calm native checkboxes beside styled switches.
    assert "accent-color:var(--accent)" in block
