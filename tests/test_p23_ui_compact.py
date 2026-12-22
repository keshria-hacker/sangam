"""P23-UI-COMPACT pins (Abhishek, 2026-12-14): compact composer,
one sidebar open/close system, a little bigger logo.

Behaviour (heights, toggle, persistence, keyboard, mobile) is proven
by the Chromium probe in the batch record; these pins stop the three
changes quietly regressing. Sidebar content law stands: the toggle is
chrome outside the sidebar, which still holds only New chat + Search
+ user profile.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _rule(css, selector):
    """All rule bodies for an exact selector, joined (base + media)."""
    bodies = re.findall(re.escape(selector) + r"\{([^}]*)\}", css)
    assert bodies, selector
    return " ".join(bodies)


def test_composer_is_compact_but_still_grows_and_scrolls():
    css = _read("css/style.css")
    # Slimmer shell: padding was space-5/6/4, row min-height 48px,
    # textarea min-height 42px with space-5 vertical padding.
    assert "padding:var(--space-3) var(--space-5) var(--space-2)" in \
        _rule(css, ".composer")
    assert "min-height:40px" in _rule(css, ".composer-row")
    area = _rule(css, ".composer-textarea")
    assert "min-height:36px" in area
    assert "padding:var(--space-3)" in area
    # Auto-grow keeps its sensible cap + internal scroll, and the
    # draft machinery is untouched (chat.js still resizes on input).
    assert "max-height:min(140px, 30dvh)" in area
    assert "overflow-y:auto" in area
    chat = _read("js/features/chat/chat.js")
    assert "ta.style.height = `${ta.scrollHeight}px`" in chat
    assert "scheduleDraftSnapshot()" in chat
    # Controls row tightened; coarse pointers keep >=40px targets.
    assert "padding:var(--space-2) var(--space-1) 0" in \
        _rule(css, ".composer-controls")
    coarse = css[css.index("@media (pointer:coarse){"):]
    assert ".pill-control" in coarse and "min-height:44px" in coarse


def test_sidebar_toggle_is_one_system_and_persists():
    html = _read("index.html")
    # One clear toggle, outside the sidebar so it stays reachable
    # when the sidebar is closed; plain label, expanded/controls.
    assert 'id="sidebarToggle"' in html
    toggle = html[html.index('id="sidebarToggle"') - 200:
                  html.index('id="sidebarToggle"') + 300]
    assert 'aria-controls="sidebar"' in toggle
    assert 'aria-expanded="true"' in toggle
    assert 'aria-label="Close sidebar"' in toggle
    assert html.index('id="sidebarToggle"') < \
        html.index('<aside class="sidebar"')
    js = _read("js/features/sidebar/sidebar.js")
    # Desktop collapse + mobile drawer go through one setter, and
    # the desktop choice persists per user (P38-CUSTOMIZE settings
    # sidebarWidth/sidebarStartsOpen; the old device layout
    # preference is read once as a fallback).
    assert "function setSidebarOpen(open)" in js
    assert "setSetting('sidebarWidth', sidebarWidth)" in js
    assert "setSetting('sidebarStartsOpen', sidebarOpen)" in js
    assert "preference.open" in js
    assert "sidebar-closed" in js
    assert "'Open sidebar'" in js and "'Close sidebar'" in js
    css = _read("css/style.css")
    assert ".app-shell.sidebar-closed .sidebar{width:0" in css
    # Mobile keeps the drawer: the desktop toggle hides there and a
    # closed desktop state never shrinks the drawer.
    mobile = css[css.index("@media (max-width:900px){"):]
    assert ".sidebar-toggle{display:none;}" in mobile


def test_logo_a_little_bigger_everywhere():
    css = _read("css/style.css")
    # Was 24/30/68/48px; modest step up at every placement, same
    # lazy artwork (no new first-load image bytes). P51B6-C: owner
    # found the mark tiny/blurry — the asset now fills its canvas
    # and mobile/sidebar boxes step to 32/40px.
    assert "width:32px; height:32px" in _rule(css, ".mobile-logo-mark")
    assert "width:40px; height:40px" in _rule(css, ".sidebar-logo-mark")
    assert "width:76px; height:76px" in _rule(css, ".welcome-logo-mark")
    assert "width:54px; height:54px" in _rule(css, ".auth-logo-mark")
    html = _read("index.html")
    # 6 placements (mobile/sidebar/welcome + 3 auth); pin was 5.
    assert html.count('src="assets/logo.png"') == 6


def test_no_duplicate_title_bar_under_tab_strip():
    html = _read("index.html")
    # The tab strip stays; the second bar repeating the page title
    # with a far-right cross is gone from every tool tab/page.
    assert 'id="tabStrip"' in html
    for gone in ("toolViewHeader", "tool-view-header", "toolViewClose",
                 "toolViewSubtitle", "tool-view-actions"):
        assert gone not in html, gone
    css = _read("css/style.css")
    assert ".tool-view-header" not in css
    js = _read("js/features/tabs/tabs.js")
    assert "toolViewClose" not in js
    assert "toolViewSubtitle" not in js
    # Heading structure stays correct for AT: the title remains as a
    # visually hidden heading, still updated per visible tab and
    # still the focus landing spot when a tool opens.
    assert '<h2 id="toolViewTitle" class="sr-only" tabindex="-1">' in html
    assert "$('#toolViewTitle')" in js
    # The one genuinely needed bar action, Close split, survives
    # relocated into the page itself; closing a tab is the tab
    # strip cross's job.
    assert 'id="toolViewSplitClose"' in html
    assert "closeSplit" in js
    assert 'class="tab-close"' in js


def test_tab_strip_a_little_smaller_not_tiny():
    css = _read("css/style.css")
    # Was space-4 top padding, space-5/7 tab padding, 13px names.
    assert "padding:var(--space-2) var(--space-6) 0" in _rule(css, ".tab-strip")
    tab = _rule(css, ".tab")
    # BB-TABS: vertical padding space-1 (28px close + 2 + 2 = 32px tab,
    # strip stays 43px); horizontal space-6 from Phase 23 stands.
    assert "padding:var(--space-1) var(--space-6)" in tab
    assert "font-size:var(--text-meta)" in tab
    # Hit areas stay usable: tab 32px (40 coarse), + button 40px,
    # close cross keeps its enlarged coarse target.
    assert "min-height:32px" in tab
    assert ".tab{min-height:44px;}" in css  # P51B89-C: coarse grew
    assert "width:36px; height:36px" in _rule(css, ".tab-add")
    assert ".tab-add{width:44px;height:44px;}" in css  # coarse, P51B89-C
