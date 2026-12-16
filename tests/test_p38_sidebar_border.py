"""P38-SIDEBAR-BORDER — compact sidebar/main-panel edge (2026-12-16).

Abhishek: "sidebar and main panel border when the mouse cursor get
touch it will showing ugly line make it compact". Root cause: the
10px .sidebar-resize grab strip painted itself solid accent on
:hover/:focus-visible — a 10px marigold bar the full height of the
window (probe: hover bg rgb(138,75,18) light / rgb(223,166,107)
dark). Fix: the strip never paints; a 2px line on the border itself
shows faint pencil on hover and calm marigold only while dragging or
keyboard-focused. The resting hairline is customizable via the
"Sidebar edge line" setting (soft/hidden/clear, default soft),
persisted + resettable through the settings schema.

These pins fail on the pre-fix tree (solid-accent hover rule present,
no ::after indicator, no sidebarBorder setting) and pass after.
Browser evidence: docs/planning/phase38/P38-SIDEBAR-BORDER.md.
"""
from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"


def _css() -> str:
    return (_FRONTEND / "css" / "style.css").read_text(encoding="utf-8")


def test_resize_strip_never_paints_solid_accent():
    css = _css()
    assert ".sidebar-resize:hover,.sidebar-resize:focus-visible{background:var(--accent);}" not in css
    # No rule gives the strip itself a non-transparent background.
    for block in re.findall(r"\.sidebar-resize(?::hover|:focus-visible)?\{([^}]*)\}", css):
        for bg in re.findall(r"background:([^;]+);", block):
            assert bg.strip() == "transparent", f"strip paints itself: {bg}"


def test_compact_two_px_indicator_states():
    css = _css()
    # Grab area + cursor unchanged: 10px, col-resize on the handle only.
    assert re.search(r"\.sidebar-resize\{\n[^}]*width:10px;[^}]*cursor:col-resize;", css)
    # 2px indicator pinned to the border edge.
    assert re.search(
        r"\.sidebar-resize::after\{[^}]*right:0; width:2px;[^}]*background:transparent;", css)
    # Hover: faint pencil line only — no accent.
    assert ".sidebar-resize:hover::after{background:var(--border);}" in css
    # Drag / keyboard focus: calm marigold; global 3px outline suppressed
    # for this control (the 2px line is its visible focus indicator).
    assert ".sidebar-resize:focus-visible{outline:none;}" in css
    assert ".sidebar.is-resizing .sidebar-resize::after{background:rgba(var(--accent-rgb),.55);}" in css


def test_edge_line_setting_soft_hidden_clear():
    css = _css()
    assert 'body[data-pref-sidebar-border="hidden"] .app-shell .sidebar{border-right-color:transparent;}' in css
    assert 'body[data-pref-sidebar-border="clear"] .app-shell .sidebar{border-right-color:var(--border);}' in css
    # Resting default stays the soft hairline; closed sidebar unaffected.
    assert "border-right:1px solid var(--border-soft);" in css
    assert ".app-shell.sidebar-closed .sidebar{width:0; border-right:none;}" in css
    # Mobile: handle hidden (drawer), unchanged.
    assert ".sidebar-resize{display:none;}" in css

    schema = (_FRONTEND / "js" / "shared" / "settings_schema.js").read_text(encoding="utf-8")
    entry = re.search(r"\{ key: 'sidebarBorder'.*?\n.*?\n.*?\}", schema, re.S)
    assert entry, "sidebarBorder missing from settings_schema.js"
    assert "label: 'Sidebar edge line'" in entry.group(0)
    assert "default: 'soft'" in entry.group(0)
    assert "category: 'appearance'" in entry.group(0)
    for value in ("soft", "hidden", "clear"):
        assert f"v: '{value}'" in entry.group(0)

    backend = (_ROOT / "mainfiles" / "backend" / "schema_migration.py").read_text(encoding="utf-8")
    assert '"sidebarBorder": {"type": "select", "default": "soft",' in backend
    assert '"options": ["soft", "hidden", "clear"]' in backend
