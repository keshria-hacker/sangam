"""Sidebar minimal (D-SB-12..D-SB-20) — static regression pins.

Why: the minimal sidebar keeps ONLY New chat, Search chats (+ the
Filters funnel docked in it) and the user profile row. Everything else
that was a sidebar button — the five rail destinations, footer
Settings, the Notifications bell, the collapse button — is gone, and
the history empty state lost its duplicate "Start a new chat" button.
Any of those quietly coming back would re-create the clutter Abhishek
asked to remove, and no behaviour test would notice the extra row — so
the minimal structure is pinned here, against the real index.html /
JS / CSS, not a fixture.

The surviving paths (palette actions, Ctrl+,, profile popup) are
covered by the rewritten browser checks in
tests/e2e/verify_app_smoke.py, tests/e2e/verify_workspace_tabs.py and
tests/test_ref4_controls.py, plus the focused probe in
~/workspace/sangam-final/logs/sidebar-minimal/.

Non-vacuity: every test here fails on the pre-minimal tree (base
bf50748f) — the removed ids / renderRail / old copy are all still
there — and passes after. (Verified by copying this file into a
pristine worktree at bf50748f; see the batch log.)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FRONTEND / rel).read_text(encoding="utf-8")


def test_removed_footer_rows_are_gone():
    """D-SB-1/2/3 (kept): no Search-everything, Theme or Inspector row in
    the sidebar footer — and no JS left wiring them."""
    html = _read("index.html")
    for removed in ("openContentSearch", "themeToggle", "inspectorBtn"):
        assert f'id="{removed}"' not in html, f"{removed} still in index.html"
    assert "openContentSearch" not in _read("js/features/palette/palette.js")
    assert "inspectorBtn" not in _read("js/features/inspector/inspector.js")
    # The [data-theme-toggle] class binding stays — but only the mobile
    # topbar carries one now; the footer has no theme toggle left.
    assert html.count("data-theme-toggle") == 1, (
        "expected exactly one [data-theme-toggle] (mobile topbar), "
        f"found {html.count('data-theme-toggle')}")


def test_rail_nav_is_gone():
    """D-SB-12: no rail nav in the sidebar — no #railNav element, no
    renderRail/markRailActive, no rail CSS, no rail init in app.js.
    NAV_ITEMS stays as the destination registry (still 5)."""
    html = _read("index.html")
    assert 'id="railNav"' not in html
    assert "rail-nav" not in html
    nav = _read("js/core/nav.js")
    assert "export function renderRail" not in nav
    assert "export function markRailActive" not in nav
    assert "function enableAndOpen" not in nav
    assert "export function setRailBadge" not in nav
    assert "NAV_ITEMS" in nav
    ids = re.findall(r"\{\s*id: '(\w+)'", nav[nav.index("export const NAV_ITEMS"):nav.index("];", nav.index("export const NAV_ITEMS"))])
    assert ids == ["home", "work", "create", "knowledge", "library"], ids
    app = _read("js/app.js")
    assert "\n  initRail();\n" not in app
    assert "loadRailFeatures" not in app
    assert "renderRail(" not in app
    assert "initNavHandlers" in app
    css = _read("css/style.css")
    for gone in (".rail-nav", ".rail-item", ".rail-label", ".rail-badge",
                 ".rail-turnon", ".rail-off"):
        assert gone not in css, f"{gone} still in style.css"


def test_settings_and_notifications_have_no_sidebar_button():
    """D-SB-13/14: no footer Settings button, no Notifications bell in
    the sidebar. Settings lives in the palette (Ctrl+,) + profile popup;
    notifications lives in the palette ("Open notifications")."""
    html = _read("index.html")
    assert 'id="sidebarSettingsBtn"' not in html
    assert 'id="notificationsBell"' not in html
    assert "sidebar-footer-btn" not in html
    assert 'data-nav="settings"' not in html
    assert "initFooterSettingsButton" not in _read("js/core/nav.js")
    # The notifications panel itself stays (the palette opens it); the
    # mobile topbar bell stays (its badge keeps working there).
    assert 'id="notificationsPanel"' in html
    assert html.count("data-notifications-bell") == 1, (
        "expected exactly one [data-notifications-bell] (mobile topbar), "
        f"found {html.count('data-notifications-bell')}")
    assert "data-notifications-badge" in html


def test_notifications_palette_action_exists():
    """D-SB-14: the palette action that replaces the sidebar bell —
    "Open notifications" opens the panel via openNotificationsPanel()."""
    palette = _read("js/features/palette/palette.js")
    assert "'notifications'" in palette or '"notifications"' in palette
    assert "Open notifications" in palette
    assert "openNotificationsPanel" in palette
    notifications = _read("js/features/notifications/notifications.js")
    assert "export function openNotificationsPanel" in notifications


def test_brand_is_plain_and_old_collapse_is_gone():
    """D-SB-15, superseded in part by P23-UI-COMPACT (Abhishek asked
    for a clear sidebar open/close toggle back): the brand stays
    non-interactive plain branding and the old collapse button/rail
    stay gone; the new toggle is chrome OUTSIDE the sidebar (so it
    stays reachable when closed), never a sidebar destination.
    Width still adjusts via the #sidebarResize separator."""
    html = _read("index.html")
    assert 'id="collapseSidebar"' not in html
    assert "sidebar-brand-toggle" not in html
    assert "sidebar-toggle-icon" not in html
    assert 'id="sidebarResize"' in html
    sidebar_js = _read("js/features/sidebar/sidebar.js")
    assert "collapseSidebar" not in sidebar_js
    assert "toggleSidebarCollapse" not in sidebar_js
    assert "renderSidebarCollapse" not in sidebar_js
    assert "getSidebarCollapsed" not in sidebar_js
    assert "setSidebarCollapsed" not in sidebar_js
    assert "getSidebarCollapsed" not in _read("js/core/state.js")
    assert "setSidebarCollapsed" not in _read("js/core/state.js")
    assert "toggleSidebarCollapse" not in _read("js/app.js")
    css = _read("css/style.css")
    assert ".sidebar.collapsed" not in css
    assert "sidebar-w-collapsed" not in css
    assert ".sidebar-brand-toggle" not in css
    # The P23 toggle sits before/outside the aside, not inside it.
    assert html.index('id="sidebarToggle"') < html.index('<aside class="sidebar"')


def test_sidebar_keeps_only_three_things():
    """D-SB-8/D-SB-12..15 + D-SB-21: the sidebar contains exactly New chat,
    the Search-chats field (Filters docked in it) and the profile row —
    nothing else that is a FUNCTION button. The one extra <button> in the
    slice is #sidebarDrawerClose (D-SB-21): the collapse button's mobile
    drawer-close role, visible only in mobile layout — drawer chrome,
    not a nav destination. The brand stays a plain span, the rail/footer
    rows are gone."""
    html = _read("index.html")
    sidebar = html[html.index('<aside class="sidebar"'):html.index('id="sidebarResize"')]
    assert 'id="newChatBtn"' in sidebar
    assert 'id="searchChats"' in sidebar
    assert 'id="chatHistoryFilters"' in sidebar
    assert 'id="profileSection"' in sidebar
    buttons = re.findall(r'<button[^>]*id="([^"]+)"', sidebar)
    # P51B111-C: #searchChatsClear is part of Search (like Filters
    # docked in the field), not a destination — Escape is not
    # reachable on a phone keyboard.
    assert buttons == ['sidebarDrawerClose', 'newChatBtn', 'searchChatsClear',
                       'chatHistoryFilters',
                       'profileSection'], f"sidebar buttons: {buttons}"
    css = _read("css/style.css")
    assert ".sidebar-drawer-close{display:none;}" in css
    mobile = css[css.index("@media (max-width:900px){"):]
    assert ".sidebar-drawer-close{display:inline-flex;}" in mobile


def test_drawer_close_button_restores_mobile_close():
    """D-SB-21 (genuine finding, fixed in-batch): deleting the collapse
    button removed the mobile drawer's only visible close control — the
    200%-zoom smoke block caught it ('Close menu' not found). The role
    survives as #sidebarDrawerClose: wired to closeMobileSidebar, focused
    on drawer-open (the base behaviour), labelled 'Close menu'."""
    html = _read("index.html")
    assert 'id="sidebarDrawerClose"' in html
    assert 'aria-label="Close menu"' in html
    sidebar_js = _read("js/features/sidebar/sidebar.js")
    assert "drawerClose: $('#sidebarDrawerClose')" in sidebar_js
    assert "elements.drawerClose?.addEventListener('click', closeMobileSidebar)" in sidebar_js
    assert "elements.drawerClose?.focus();" in sidebar_js
    assert "collapseSidebar" not in sidebar_js


def test_archived_pill_and_pills_row_are_gone():
    """D-SB-4/5 (kept): no Archived pill, no pills row; Filters is the docked
    icon-button inside the search field."""
    html = _read("index.html")
    assert "showArchivedChats" not in html
    assert "sidebar-history-actions" not in html
    search = html[html.index('class="sidebar-search"'):html.index('id="chatHistory"')]
    assert 'id="chatHistoryFilters"' in search
    assert "sidebar-search-filter" in search
    sidebar_js = _read("js/features/sidebar/sidebar.js")
    assert "showArchivedChats" not in sidebar_js
    assert "archiveToggle" not in sidebar_js
    assert "Show archived" in sidebar_js
    assert "data-archived-toggle" in sidebar_js
    assert ".sidebar-history-actions" not in _read("css/style.css")


def test_filters_dialog_fields_stack_vertically():
    """D-SB-4 (found while implementing): the file-preview dialog's
    button-row rule (.file-preview-dialog form:not([hidden]){display:
    flex}) outranks the filter dialog's plain grid rule, so the fields
    used to land in one horizontal row overflowing left — the leftmost
    fields were unreachable by mouse. The override below must outrank
    it, or the "Show archived" checkbox is unclickable."""
    css = _read("css/surfaces.css")
    # FIX26-C: fix22 folded this into the shared :is() field-dialog
    # rule; same outranking grid, new selector spelling.
    assert ".file-preview-dialog:is(.chat-history-filter-dialog" in css
    assert "form:not([hidden]){display:grid" in css


def test_new_chat_has_no_kbd_chip_and_profile_has_a_separator():
    """D-SB-7 (kept): the Ctrl K chip is gone from New chat; the profile row
    gains a hairline above it."""
    html = _read("index.html")
    new_chat = html[html.index('id="newChatBtn"'):html.index('class="sidebar-search"')]
    assert "<kbd" not in new_chat
    assert "kbd-hint" not in html
    css = _read("css/style.css")
    assert ".new-chat-btn .kbd-hint" not in css
    assert ".rail-bottom" not in css
    profile = css[css.index("\n.profile-section{"):css.index("\n.profile-section{") + 400]
    assert "border-top:1px solid var(--border-soft)" in profile


def test_history_empty_state_is_plain_text():
    """D-SB-16: the "Start a new chat" inline button is gone (it
    duplicated New chat); the empty state is plain "No conversations
    yet." text inside #chatHistory."""
    sidebar_js = _read("js/features/sidebar/sidebar.js")
    assert "No conversations yet. Start one below." not in sidebar_js
    assert "'No conversations yet.'" in sidebar_js
    assert "'Start a new chat'" not in sidebar_js
    assert "no-results-action" not in sidebar_js
    css = _read("css/style.css")
    assert ".no-results-action" not in css
    assert ".no-results-message" not in css


def test_settings_nav_labels_all_settings():
    """P51B84-SETTINGS supersedes D-SB-9: the Most-used shortcut list
    (and its divider/"All settings" label) repeated sections already
    in the categories — one nav list now, nothing to separate."""
    settings_page = _read("js/features/settings/settings_page.js")
    assert "QUICK_LINKS" not in settings_page
    assert "sp-quick-link" not in settings_page


def test_profile_popup_is_the_secondary_drawer():
    """D-SB-19 (research idea 3): the profile popup reaches Settings
    (Preferences + Account Settings), Usage, Keyboard shortcuts and
    Logout — the single drawer for secondary things."""
    html = _read("index.html")
    for row in ("accountSettingsBtn", "preferencesBtn", "usageBtn",
                "shortcutsBtn", "logoutBtn"):
        assert f'id="{row}"' in html, f"{row} missing from profile popup"
    auth = _read("js/features/auth/auth.js")
    assert "usageBtn" in auth
    assert "showToolSection('settings', 'usage')" in auth
    assert "shortcutsBtn" in auth
    assert "openShortcuts" in auth


def test_shortcuts_modal_is_reachable_from_namespace():
    """D-SB-19 (genuine finding, fixed in-batch): the shortcuts modal
    opener must be assigned in setupGlobalNamespace's literal.
    It used to be a guarded assignment inside initGlobalListeners —
    but initGlobalListeners runs at page load, before the namespace
    exists (setupGlobalNamespace runs after login and overwrites
    window.sangamApp with a fresh literal), so the guard always failed
    and window.sangamApp.openShortcuts was never set: the palette
    "Keyboard shortcuts" action and the profile-popup row were dead
    no-ops (only Ctrl+/ worked). The opener is hoisted to module level
    now and named in the literal."""
    app = _read("js/app.js")
    assert "openShortcuts: openShortcutsModal" in app
    assert "\nfunction openShortcutsModal()" in app
    assert "\n  if (window.sangamApp) window.sangamApp.openShortcuts" not in app


def test_dead_expand_sidebar_refs_are_gone():
    """D-SB-10 (opportunistic, kept): #expandSidebar exists nowhere — not in
    the HTML, not in sidebar.js, not in app.js."""
    assert "expandSidebar" not in _read("index.html")
    assert "expandSidebar" not in _read("js/features/sidebar/sidebar.js")
    assert "expandSidebar" not in _read("js/app.js")


def test_top_level_destination_count():
    """D-SB-12: the IA count still reads 5 top-level destinations off
    NAV_ITEMS — the destinations exist, only the sidebar rail is gone."""
    scripts_dir = _ROOT / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import count_docs_numbers

    assert count_docs_numbers.count()["top_level_destinations"] == 5
