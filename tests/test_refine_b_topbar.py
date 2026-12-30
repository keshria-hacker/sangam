"""Refine lane B pins: top bar/tabs, popup/toast feel, focus ring.

Owner order 2026-12-26 (refine): Chrome-style merged tab row —
the + sits right after the last tab instead of stranded at the
far edge of a mostly-empty strip; tabs shrink evenly like
Chrome instead of long titles hogging width while neighbours
cramp to a letter; no green countdown line on toasts; popups
fade/rise in like modals instead of popping dead; the focus
ring is a calm 2px line, not a 3px bracket frame.

Geometry proven in Chromium (mocked API, desktop 1440 + 390px):
before — + at x1396 with one Chat tab, 12 tabs uneven
65-160px, toast bar 3px green animating, profile popup
animation none. After — see CHANGELOG refine-b entry.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
TOAST = (FE / "js/shared/toast.js").read_text(encoding="utf-8")
INDEX = (FE / "index.html").read_text(encoding="utf-8")


def test_plus_follows_last_tab_chrome_style():
    # The list shrink-wraps its tabs; + is next to the last tab,
    # and only when the strip fills does the list scroll.
    assert ".tab-list{display:flex; align-items:flex-end; gap:var(--space-2); flex:0 1 auto;" in CSS
    assert "flex:1 1 auto; min-width:0; overflow-x:auto" not in CSS


def test_tabs_shrink_evenly():
    # Equal basis: every tab starts the same width and they
    # shrink together; a long title truncates inside its tab.
    assert "flex:1 1 160px; min-width:96px; max-width:200px" in CSS


def test_no_toast_countdown_line():
    assert "toast-bar" not in CSS
    assert "toast-bar" not in TOAST
    assert "toastShrink" not in CSS
    assert "toastShrink" not in TOAST
    # Pause-on-hover/focus still re-arms dismissal from the
    # time actually left, now tracked in JS, not read off a bar.
    assert "_remaining" in TOAST
    # Hover pause is real: the body takes pointer events again
    # (container sits below the chrome, never over the strip).
    assert ".toast{pointer-events:auto;}" in CSS
    assert ".toast{pointer-events:none;}" not in CSS


def test_popups_fade_in_like_modals():
    assert "@keyframes popIn" in SURFACES
    assert ".profile-popup.show{animation:popIn" in SURFACES
    assert ".tool-picker-menu{" in SURFACES
    assert "animation:popIn var(--dur-fast) var(--ease)" in CSS


def test_calm_focus_ring_not_bracket_frame():
    assert ":focus-visible{outline:2px solid var(--focus-ring); outline-offset:2px;}" in CSS
    assert ":focus-visible{outline:3px solid var(--focus-ring); outline-offset:3px;}" not in CSS


def test_mobile_top_row_logo_only_no_written_name():
    # Owner law: no written "Sangam" in the top row; the current
    # logo mark alone carries the brand on phones too.
    assert '<span>Sangam</span>' not in INDEX
    assert "mobile-logo-mark" in INDEX
