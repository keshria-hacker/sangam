"""P22-UI15 round-15 pins: keyboard journeys inside tabs.

Audit beyond rounds 12-14 (silent copy, warning toasts, loading
semantics, workflow connect port): the slide canvas was pointer-only
(blocks not focusable, edit on double-click, resize by drag) and its
re-renders dropped keyboard focus to the page top; the Create hub's
New/Export menus claimed role=menu without the keyboard pattern the
History menu already had, and closing them by clicking elsewhere left
aria-expanded="true" lying. Behaviour is proven by the Chromium probe
in the batch record; these pins stop regression.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_slide_blocks_keyboard_reachable_move_resize_edit():
    slides = _read("js/features/create/slide_editor.js")
    # Editable blocks are Tab stops with a plain name + the keys;
    # thumbnails/Present stay non-focusable (decoration of canvas).
    assert "el.tabIndex = 0" in slides
    assert "Arrow keys move" in slides
    assert "Alt+arrow keys resize" in slides
    # Focus selects (block tools appear without a pointer).
    assert "el.addEventListener('focus'" in slides
    # Arrows move, Alt+arrows resize, Enter/F2 edits text/table.
    assert "event.altKey" in slides
    assert "['Enter', 'F2']" in slides
    # Canvas label tells the keyboard route, not only drag/double-click.
    assert "Tab to a block" in slides


def test_slide_rerenders_keep_keyboard_focus():
    slides = _read("js/features/create/slide_editor.js")
    # Re-rendering the list/canvas restores focus to the same slide /
    # block instead of dropping it to <body>.
    assert "data-slide-id" in slides
    assert "restoreListFocus" in slides
    assert "restoreCanvasFocus" in slides
    # Finishing a text edit by keyboard returns to the block.
    assert "refocusBlock" in slides
    # Deleting the selected block/slide does not strand focus.
    assert "focusAfterDelete" in slides


def test_create_menus_keyboard_and_honest_expanded():
    hub = _read("js/features/create/hub.js")
    # New menu announces itself like Export/History already did.
    assert 'id="createNewBtn" aria-haspopup="menu" aria-expanded="false"' in hub
    assert 'role="menuitem" data-newtype' in hub
    # One shared keyboard pattern: arrows open/move, Escape closes
    # and returns focus, leaving the wrap closes.
    assert "wireMenuKeyboard" in hub
    assert "wireMenuKeyboard(btn, menu, '[data-newtype]')" in hub
    # RZ-C: export keyboard also covers the source item.
    assert "wireMenuKeyboard(exportBtn, exportMenu, '[data-export], [data-export-source]')" in hub
    # Closing every menu resets every opener, not only History.
    assert "menu.parentElement?.querySelector('[aria-expanded]')" in hub


def test_create_menus_and_slide_resize_fit_touch_and_mobile():
    css = _read("css/style.css")
    # Menus never wider than the screen, and clamped on-screen
    # wherever their button wrapped to (360px probe caught both
    # directions of overflow).
    assert ".create-new-menu{max-width:calc(100vw - 2rem)}" in SURFACES
    hub = _read("js/features/create/hub.js")
    assert "clampMenuToScreen(menu)" in hub
    assert "clampMenuToScreen(exportMenu)" in hub
    # Resize handle is a real touch target on coarse pointers.
    assert "@media(pointer:coarse){.slide-resize{width:24px;height:24px}}" in css
    # Keyboard-focused block shows the same ring as selected.
    assert ".slide-block:focus-visible" in SURFACES
