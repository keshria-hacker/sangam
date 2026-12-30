"""P51B112-C: Ctrl+K / command palette / New chat sidebar reset.

Measured at base e97b911ed (1280 + 390): Ctrl+K and palette New
chat left the old sidebar search view, palette/welcome hints lied
after a rebind, reversed multi-word queries matched nothing,
Home/End/Page keys were dead, IME Enter ran commands and IME
Escape closed the palette, mode switch wiped typed words, Export
with no chat opened a dead dialog, Ctrl+P opened under modal
dialogs, repeated Enter re-ran commands, counts unannounced,
desktop mode buttons 36px, phone list stopped at 320px.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")
APP = (ROOT / "mainfiles/frontend/js/app.js").read_text(encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
PALETTE = (ROOT / "mainfiles/frontend/js/features/palette/palette.js").read_text(
    encoding="utf-8")
SIDEBAR = (ROOT / "mainfiles/frontend/js/features/sidebar/sidebar.js").read_text(
    encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")


def test_every_new_chat_resets_sidebar():
    assert "export function resetHistoryView()" in SIDEBAR
    assert "resetSidebar = true" in CHAT
    assert "if (resetSidebar && !preserveDraft) resetHistoryView();" in CHAT
    # Delete/archive side-effect fresh chat keeps the working view.
    assert SIDEBAR.count("callChatModule('startNewChat', { resetSidebar: false })") == 2
    # Ctrl+K already-new resets too.
    assert APP.count("sidebarResetHistoryView();") == 2


def test_hints_name_effective_bindings():
    assert "bindingDisplayParts(effective[id]).join('+')" in PALETTE
    assert "hint: 'Ctrl+K'" not in PALETTE
    assert 'data-shortcut-hint="new-chat"' in HTML
    assert 'data-shortcut-hint="open-palette"' in HTML
    assert "function refreshShortcutHints()" in APP
    assert "e.detail?.key === 'customShortcuts'" in APP


def test_palette_keyboard_and_matching():
    assert "if (e.isComposing || e.keyCode === 229) return;" in PALETTE
    assert "e.key === 'Home'" in PALETTE and "e.key === 'End'" in PALETTE
    assert "moveSelection(10, false)" in PALETTE
    assert "e.key === 'Enter' && !e.repeat" in PALETTE
    assert "if (!isPaletteOpen() || runningAction) return;" in PALETTE
    assert ".every((term) => haystack.includes(term))" in PALETTE


def test_palette_state_truth():
    # Mode switch keeps words; Search-everything command does not
    # search its own name.
    assert "const keepQuery = preserveQuery ?? wasOpen;" in PALETTE
    assert "preserveQuery: false" in PALETTE
    # Export says no-chat before any dialog.
    export = PALETTE[PALETTE.index("function openExportFormatDialog"):]
    assert export.index("No active chat to export") < export.index("createElement('dialog')")
    # Not under a modal dialog / behind login (palette + app stub).
    assert "document.querySelector('dialog[open]')" in PALETTE
    assert "document.querySelector('dialog[open]')" in APP
    # Counts announced in command mode; malformed content rows safe.
    assert "status.className = contentSearch ? 'palette-empty' : 'sr-only';" in PALETTE
    assert "Array.isArray(chats)" in PALETTE
    assert "chat.title || 'Untitled chat'" in PALETTE


def test_palette_geometry_css():
    assert ".palette-modes button.btn-sm{min-height:40px;}" in CSS
    assert ".palette-item>span{min-width:0;" in CSS
    assert ".palette-list{flex:1; max-height:none;}" in CSS
    assert "hints name the effective" in DESIGN
    assert "multi-word search matches in any order" in DESIGN
    assert "palette never opens under a modal" in DESIGN
