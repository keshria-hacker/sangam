"""P51B114-C: artifacts right (side) panel.

Measured at base 31bcd7742 (1280x900 + 390x844): Close split covered
the panel's Delete button (798px2 at 30% share), Escape while typing
in the composer/document editor closed the panel, Escape on the
divider dropped focus to <body>, pointercancel left the divider drag
live (hover resized to 70%), phone Tab walked into the chat hidden
under the sheet, aria-multiselectable sat invalidly on the tablist,
and the divider announced no % value.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
TABS = (ROOT / "mainfiles/frontend/js/features/tabs/tabs.js").read_text(
    encoding="utf-8")
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")


def test_close_split_reserves_its_row():
    assert ".tool-view:has(>#toolViewSplitClose:not(.hidden))" \
        " .tool-view-body{padding-top:calc(var(--space-10) + var(--space-24) + var(--space-4));}" in CSS
    assert '[data-split-pane="secondary"]' \
        "{padding-top:calc(var(--space-8) + var(--space-24) + var(--space-4));}" in CSS
    assert ".chat-view:has(>#toolViewSplitClose:not(.hidden))" \
        " .chat-column{padding-top:calc(var(--space-6) + var(--space-24) + var(--space-4));}" in CSS
    assert 'title="Close the side panel — its tab stays open"' in HTML


def test_escape_never_closes_panel_while_typing():
    assert "event.isComposing" in TABS
    assert "input, textarea, select, [contenteditable]" in TABS


def test_close_split_focus_return_includes_divider():
    close = TABS[TABS.index("function closeSplit()"):]
    close = close[:close.index("\n}\n")]
    assert "document.activeElement === $('#panelDivider')" in close
    assert "document.activeElement === $('#toolViewSplitClose')" in close


def test_pointercancel_ends_divider_drag():
    # P51B126-C: cancel reverts to the drag-start share (applying the
    # cancel position jumped the panel to an extreme and saved it).
    assert "document.addEventListener('pointercancel', cancel);" in TABS
    assert "document.removeEventListener('pointercancel', cancel);" in TABS


def test_phone_sheet_makes_under_pane_inert():
    assert "const sheet = panelOpen && !wideWorkspace.matches;" in TABS
    assert "el.inert = sheet && el === under;" in TABS
    assert "panelFor(besideTabId)?.focus()" in TABS


def test_tab_truth_and_divider_value_text():
    assert "aria-multiselectable" not in TABS
    assert "divider.setAttribute('aria-valuetext', `${panelShare()}%`);" in TABS
    assert "divider.setAttribute('aria-valuetext', `${clamped}%`);" in TABS
    assert "aria-valuemin', '30'" in TABS
    assert "aria-valuemax', '70'" in TABS


def test_design_records_panel_rules():
    assert "never covered by the Close row" in DESIGN
    assert "only when not typing" in DESIGN
    assert "pane under it is inert" in DESIGN
