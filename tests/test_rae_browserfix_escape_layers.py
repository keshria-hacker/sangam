"""RAE browserfix: one Escape closes one layer (drawer vs split).

Browser-release failure (twice, 555 PASS then the zoom journey):
at 200% zoom with Chat as a sheet beside Knowledge/Projects, the
journey opened the phone drawer, pressed Escape, opened/closed the
tab picker, then focused the Projects "Name" field — focus was a
no-op because #toolView was still inert under the Chat sheet.

Root cause, measured in Chromium (instrumented --zoom-only):
- At base 0a8aec77d the drawer Escape ALSO closed the split
  (workspace data-main-split gone, Chat hidden, toolView not
  inert), so the Name field was focusable and the journey passed
  on a double-close defect: sidebar.js registered its document
  keydown handler before tabs.js, closed the drawer and removed
  role="dialog" from the sidebar, so the tabs split-Escape
  handler's [role="dialog"] exclusion no longer matched and it
  closed the split on the same keypress.
- RAE-F lazy-loads sidebar.js, so its handler now registers
  after tabs.js: the tabs handler runs first, sees the drawer
  dialog, and correctly leaves the split; the drawer closes.
  One Escape, one layer — the correct behaviour the journey's
  expectation had never actually tested.

Fix: the drawer Escape marks the event consumed
(preventDefault, like the picker/menu Escape handlers) and the
split Escape respects a consumed event, so layering no longer
depends on handler registration order. The zoom journey now
asserts the split survives the drawer/picker Escapes and closes
the side panel explicitly before focusing the Projects name.
"""
from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
_JS = _ROOT / "mainfiles/frontend/js"
SIDEBAR = (_JS / "features/sidebar/sidebar.js").read_text(encoding="utf-8")
TABS = (_JS / "features/tabs/tabs.js").read_text(encoding="utf-8")
SMOKE = (_ROOT / "tests/e2e/verify_app_smoke.py").read_text(encoding="utf-8")


def test_drawer_escape_consumes_the_event():
    handler = SIDEBAR[SIDEBAR.index("P51B100-C: judge by the event target"):]
    handler = handler[:handler.index("closeContextMenu")]
    assert "mobile-open" in handler
    # Consumed before/with closing, so no later document handler
    # (split, context menu layers) reuses the same Escape.
    assert "e.preventDefault()" in handler
    assert handler.index("e.preventDefault()") < handler.index(
        "closeMobileSidebar()")


def test_split_escape_respects_consumed_event():
    handler = TABS[TABS.index("document.addEventListener('keydown', (event) => {\n"
                              "    if (event.key !== 'Escape'"):]
    handler = handler[:handler.index("closeSplit();")]
    assert "event.defaultPrevented" in handler
    # The dialog/menu/listbox exclusions stay as the second guard
    # for handlers that run after this one.
    assert '[role="dialog"]' in handler


def test_zoom_journey_asserts_layered_escape():
    zoom = SMOKE[SMOKE.index("def verify_workspace_browser_zoom"):]
    # Drawer Escape closes only the drawer: the Chat sheet split
    # is still open afterwards.
    drawer = zoom.index("expect(page.get_by_role('button', name='Open menu'))"
                        ".to_be_focused()")
    after_drawer = zoom[drawer:drawer + 600]
    assert "data-main-split', 'secondary'" in after_drawer
    # The Projects name sits under the inert sheet until the
    # panel is closed explicitly — never by a stray Escape.
    name = zoom.index("project_name.focus()")
    before_name = zoom[max(0, name - 800):name]
    assert "Close side panel" in before_name
