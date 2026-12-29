"""P51B100-C: nav / search / tabs / profile defects.

Measured at base 24bbb36f0 (probe_p51b100_c_nav, 1280x900 +
390x844): sidebar law, search filter/no-match/Escape/ArrowDown/
Enter, tab arrows/Home/End/close and the sign-out confirm all
worked; overflow 0, unnamed 0.

Defects: (1) overlays opened from the phone drawer lost Tab to the
drawer's focus trap — profile popup Tabbed to "Close menu", the
chat-actions menu Tabbed out and closed (desktop too, to the skip
link), and the native filters dialog could not Tab at all;
(2) Escape in the profile popup / shortcuts help also closed the
drawer; (3) chat-menu rows 36px on coarse pointers, Pin and a
scrim tap dropped focus to <body>; (4) tab-picker search
ArrowDown landed on the All/Hide toggle, so Down+Enter hid the
results; (5) profile -> Settings changed the panel without
moving focus, unlike Privacy/Usage in the same menu.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = ((FE / "css/style.css").read_text(encoding="utf-8")
       + (FE / "css/surfaces.css").read_text(encoding="utf-8"))  # load order; RAK-F deferral
AUTH = (FE / "js/features/auth/auth.js").read_text(encoding="utf-8")
SIDEBAR = (FE / "js/features/sidebar/sidebar.js").read_text(encoding="utf-8")
TABS = (FE / "js/features/tabs/tabs.js").read_text(encoding="utf-8")
APP = (FE / "js/app.js").read_text(encoding="utf-8")
TRAP = (FE / "js/shared/focus_trap.js").read_text(encoding="utf-8")


def test_native_modal_dialog_supersedes_older_traps():
    body = TRAP.split("function onKey(e) {")[1].split("const focusable")[0]
    assert "document.querySelector('dialog[open]')" in body
    assert "if (modal && !container.contains(modal)) return;" in body


def test_profile_popup_registers_shared_trap():
    # RL-E widened the import with the overlay-history helpers.
    assert "popOverlayHistory, pushOverlayHistory, trapFocus," in AUTH
    assert "} from '../../shared/focus_trap.js';" in AUTH
    show = AUTH.split("function showProfilePopup() {")[1] \
        .split("function hideProfilePopup()")[0]
    assert "_releasePopupTrap = trapFocus(elements.profilePopup," in show
    hide = AUTH.split("function hideProfilePopup() {")[1] \
        .split("export function closeProfilePopup")[0]
    assert "_releasePopupTrap?.();" in hide
    # The hand-rolled Tab trap that lost to the drawer trap is gone.
    assert "Trap focus inside popup" not in AUTH


def test_chat_menu_registers_trap_and_pin_keeps_focus():
    menu = SIDEBAR.split("function showContextMenu(")[1] \
        .split("function closeContextMenu()")[0]
    assert "releaseContextMenuTrap = trapFocus(_contextMenuEl," in menu
    close = SIDEBAR.split("function closeContextMenu() {")[1] \
        .split("function startInlineRename")[0]
    assert "releaseContextMenuTrap?.();" in close
    pin = menu.split("action === 'pin'")[1].split("action === 'delete'")[0]
    assert "togglePin(chatId);" in pin
    assert ".chat-item-menu-btn`)?.focus();" in pin


def test_drawer_escape_judges_event_target_not_restored_focus():
    assert "elements.sidebar.contains(e.target)" in SIDEBAR
    assert "elements.sidebar.contains(document.activeElement)) {\n      closeMobileSidebar" \
        not in SIDEBAR


def test_scrim_tap_lands_focus_on_menu_button():
    scrim = SIDEBAR.split("elements.sidebarScrim?.addEventListener('click'")[1] \
        .split("elements.searchChats?.addEventListener('input'")[0]
    assert "closeMobileSidebar();" in scrim
    assert "visibleSidebarToggle()?.focus();" in scrim


def test_picker_arrowdown_lands_on_first_match_not_toggle():
    # The result list now excludes the entire browse section, including
    # the disclosure. Keyboard and pointer order follow these same nodes.
    assert "browse.hidden = true" in TABS
    assert "results.replaceChildren(...matches.map(({ button }) => button))" in TABS
    assert "visibleButtons().at(event.key === 'ArrowDown' ? 0 : -1)?.focus()" in TABS
    assert "visibleButtons()[0]?.click()" in TABS


def test_settings_navigation_moves_focus_like_other_pages():
    nav = APP.split("registerNavHandler('settings'")[1].split("});")[0]
    assert "showTool('settings');" in nav
    assert "openToolTab('settings')" not in APP


def test_menu_rows_keep_coarse_touch_floor():
    assert ".tab-context-menu button{min-height:44px;}" in CSS
    assert ".chat-context-menu button{min-height:44px;}" in CSS
    coarse = CSS.index(".chat-context-menu button{min-height:44px;}")
    assert "@media (pointer:coarse){" in CSS[coarse - 400:coarse]
    # After the 36px menu-rhythm rule it must beat.
    assert coarse > CSS.index(".chat-context-menu button{min-height:36px;")
