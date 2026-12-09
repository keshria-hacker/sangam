"""Sidebar cleanup (D-SB-1..D-SB-11) — static regression pins.

Why: the cleanup removes three footer rows, moves Settings out of the
rail, consolidates Archived/Filters, and rewords the history empty
state. Any of those quietly coming back (a re-added button, a rail
Settings item, the old "Start one below." copy) would re-create the
clutter Abhishek asked to remove, and no behaviour test would notice
the extra row — so the cleaned structure is pinned here, against the
real index.html / JS / CSS, not a fixture.

These are static pins, not browser tests: the behaviour behind them
(the theme cycle via Ctrl+Shift+T, the palette search via
Ctrl+Shift+F, the archived view via the Filters-dialog checkbox, the
gated Filters button on a zero-chat account, the footer Settings
action) is covered by the rewritten browser checks in
tests/test_ref4_controls.py, tests/e2e/verify_app_smoke.py and
tests/e2e/verify_workspace_tabs.py.

Non-vacuity: every test here fails on the pre-cleanup tree (base
f332694f) — the removed ids / NAV_BOTTOM / old copy are all still
there — and passes after. (Verified by copying this file into a
pristine worktree at f332694f; see the batch log.)
"""
from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FRONTEND / rel).read_text(encoding="utf-8")


def test_removed_footer_rows_are_gone():
    """D-SB-1/2/3: no Search-everything, Theme or Inspector row in the
    sidebar footer — and no JS left wiring them."""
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


def test_settings_lives_in_the_footer_not_the_rail():
    """D-SB-6: Settings is a footer row with the same view:settings
    action; the rail renders five destinations only."""
    html = _read("index.html")
    assert 'id="sidebarSettingsBtn"' in html
    footer = html[html.index('class="sidebar-footer"'):html.index('id="profileSection"')]
    assert 'data-nav="settings"' in footer
    nav = _read("js/core/nav.js")
    assert "export const NAV_BOTTOM" not in nav
    assert "NAV_BOTTOM = [" not in nav
    assert "initFooterSettingsButton" in nav
    assert "navigate('view:settings')" in nav
    ids = re.findall(r"\{\s*id: '(\w+)'", nav[nav.index("export const NAV_ITEMS"):nav.index("];", nav.index("export const NAV_ITEMS"))])
    assert ids == ["home", "work", "create", "knowledge", "library"], ids


def test_archived_pill_and_pills_row_are_gone():
    """D-SB-4/5: no Archived pill, no pills row; Filters is the docked
    icon-button inside the search field."""
    html = _read("index.html")
    assert "showArchivedChats" not in html
    assert "sidebar-history-actions" not in html
    search = html[html.index('class="sidebar-search"'):html.index('id="railNav"')]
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
    css = _read("css/style.css")
    assert ".file-preview-dialog.chat-history-filter-dialog form:not([hidden]){display:grid" in css


def test_new_chat_has_no_kbd_chip_and_profile_has_a_separator():
    """D-SB-7: the Ctrl K chip is gone from New chat; the profile row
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


def test_history_empty_state_is_reworded_with_an_action():
    """D-SB-7: "Start one below." is gone; the empty state reads
    "No conversations yet." with an inline "Start a new chat" button
    that stays inside #chatHistory."""
    sidebar_js = _read("js/features/sidebar/sidebar.js")
    assert "No conversations yet. Start one below." not in sidebar_js
    assert "'No conversations yet.'" in sidebar_js
    assert "'Start a new chat'" in sidebar_js
    assert "no-results-action" in sidebar_js
    assert "no-results-message" in sidebar_js
    css = _read("css/style.css")
    assert ".no-results-action" in css
    assert ".no-results-message" in css


def test_settings_nav_labels_all_settings():
    """D-SB-9: a divider + "All settings" label separates Most-used
    from the category list in renderCats."""
    settings_page = _read("js/features/settings/settings_page.js")
    assert "'All settings'" in settings_page
    assert "sp-cats-divider" in settings_page
    assert ".sp-cats-divider" in _read("css/style.css")


def test_dead_expand_sidebar_refs_are_gone():
    """D-SB-10 (opportunistic): #expandSidebar exists nowhere — not in
    the HTML, not in sidebar.js, not in app.js."""
    assert "expandSidebar" not in _read("index.html")
    assert "expandSidebar" not in _read("js/features/sidebar/sidebar.js")
    assert "expandSidebar" not in _read("js/app.js")


def test_rail_count_is_five():
    """D-SB-6/8: the IA counter reads five rail destinations off the
    same NAV_ITEMS array the UI renders from."""
    import sys

    scripts_dir = _ROOT / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import count_docs_numbers

    assert count_docs_numbers.count()["rail_destinations"] == 5
