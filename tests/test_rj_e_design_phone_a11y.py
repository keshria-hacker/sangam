"""Round J lane E: settings design customisation, phone
gestures/navigation, accessibility screen-reader labels.

Real-Chromium evidence (desktop 1366 + phone 390, isolated backend):
every settings category scanned for unnamed controls and sub-44px
targets, design controls exercised (colour-vision modes, presets,
sliders, reset), drawer opened/closed by tap, scrim, Escape, Back
and swipe, focus visibility checked by keyboard. Five genuine
defects were reproduced and fixed:

1. "Larger touch areas" (accessibilityMode) measured the same 40px
   as the default on desktop (tabs 32px); only phones reached the
   44px floor. It now means 44px everywhere.
2. The phone drawer could not be swiped away, and a sideways swipe
   on chat became the browser's swipe-back, leaving Sangam.
3. The open drawer trapped Tab but was not modal for a screen
   reader: browse mode could read/activate the page behind it.
4. Design sliders announced raw stored numbers (interface size
   "1.05", background "35") instead of the words shown (105%, 35%).
5. The phone theme toggle never named the current theme, and
   resizing phone->desktop with the drawer open dropped focus to
   <body> (restored to the now-hidden phone menu button).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles/frontend"
CSS = (FRONTEND / "css/style.css").read_text(encoding="utf-8")
SIDEBAR = (FRONTEND / "js/features/sidebar/sidebar.js").read_text(
    encoding="utf-8")
APPEARANCE = (FRONTEND / "js/features/settings/appearance.js").read_text(
    encoding="utf-8")
THEME_TOKENS = (FRONTEND / "js/features/settings/theme_tokens.js").read_text(
    encoding="utf-8")
INDEX = (FRONTEND / "index.html").read_text(encoding="utf-8")


def test_larger_touch_areas_means_44px_everywhere():
    # The base rule and the composer caps that held it at 40px.
    assert 'body[data-pref-accessibility-mode="true"] button,' \
        'body[data-pref-accessibility-mode="true"] input,' \
        'body[data-pref-accessibility-mode="true"] select' \
        '{min-height:44px;}' in CSS
    assert 'accessibility-mode="true"] button,body' \
        '[data-pref-accessibility-mode="true"] input,body' \
        '[data-pref-accessibility-mode="true"] select' \
        '{min-height:40px;}' not in CSS
    assert '.composer-controls :is(button,input,select)' \
        '{min-height:40px;}' not in CSS
    assert '.composer-controls .pill-control{min-height:40px;}' not in CSS
    # Icon buttons and tabs carry fixed 32-40px sizes; min sizes win.
    assert ':is(.icon-btn,.tab-add,.send-btn,.chat-item-menu-btn,' \
        '.toast-close){min-width:44px;min-height:44px;}' in CSS
    assert ':is(.tab,.sp-cat,.sg-segment,.chat-item,summary)' \
        '{min-height:44px;}' in CSS


def test_sideways_swipe_does_not_leave_sangam():
    assert "html,body{overscroll-behavior-x:none;}" in CSS
    # Vertical overscroll (pull-to-refresh) is deliberately kept.
    assert "overscroll-behavior:none" not in CSS.replace(
        "overscroll-behavior-x:none", "")


def test_drawer_swipe_to_close():
    assert "onDrawerTouchStart" in SIDEBAR
    assert "onDrawerTouchEnd" in SIDEBAR
    # Clear sideways drag toward the drawer's edge; RTL flips.
    assert "const closing = document.documentElement.dir === 'rtl'" \
        " ? dx : -dx;" in SIDEBAR
    assert "closing > 56 && closing > Math.abs(dy) * 1.5" in SIDEBAR
    # Passive: vertical scrolling and taps are never blocked.
    assert "{ passive: true }" in SIDEBAR
    swipe = SIDEBAR[SIDEBAR.index("onDrawerTouchStart"):]
    assert "preventDefault" not in swipe[:1200]


def test_open_drawer_is_modal_for_screen_readers():
    assert "elements.sidebar?.setAttribute('role', 'dialog');" in SIDEBAR
    assert "elements.sidebar?.setAttribute('aria-modal', 'true');" \
        in SIDEBAR
    assert "'.main-panel, .mobile-topbar'" in SIDEBAR
    assert "el.toggleAttribute('inert', drawerOpen);" in SIDEBAR
    # Never before sign-in: the auth overlay owns inert then.
    assert "if (!elements.appShell?.hasAttribute('inert'))" in SIDEBAR
    # Desktop landmark restored when the drawer closes.
    assert "elements.sidebar?.removeAttribute('role');" in SIDEBAR
    assert "elements.sidebar?.removeAttribute('aria-modal');" in SIDEBAR


def test_close_uninerts_before_restoring_focus():
    close = SIDEBAR[SIDEBAR.index("export function closeMobileSidebar"):]
    close = close[:close.index("\n}\n")]
    assert close.index("applySidebarState();") \
        < close.index("visibleSidebarToggle()?.focus();")


def test_breakpoint_change_never_drops_focus_to_body():
    handler = SIDEBAR[SIDEBAR.index(
        "function onSidebarBreakpoint()"):]
    assert "active.offsetParent === null" in handler
    assert "focusInside && elements.sidebar?.hasAttribute('inert')" in handler
    assert "before && before !== document.body && lost" in handler


def test_design_sliders_announce_shown_words():
    # Initial values in the rendered markup.
    assert 'aria-label="Text size" aria-valuetext="${fontSize} pixels"' \
        in THEME_TOKENS
    assert 'aria-valuetext="${Math.round(uiScale * 100)} percent"' \
        in THEME_TOKENS
    assert 'aria-valuetext="${bgPct} percent"' in THEME_TOKENS
    # And kept in step while dragging / arrowing.
    assert "size.setAttribute('aria-valuetext', `${size.value} pixels`);" \
        in THEME_TOKENS
    assert "scale.setAttribute('aria-valuetext'," in THEME_TOKENS
    assert "bg.setAttribute('aria-valuetext', `${bg.value} percent`);" \
        in THEME_TOKENS
    assert "tabbarStrength.setAttribute('aria-valuetext'," \
        " `${pct} percent`);" in THEME_TOKENS
    assert "range.setAttribute('aria-valuetext', `${range.value} pixels`);" \
        in THEME_TOKENS
    # No design slider is left without a label.
    lines = THEME_TOKENS.splitlines()
    for i, line in enumerate(lines):
        if 'type="range"' in line:
            assert "aria-label" in "".join(lines[i:i + 3])


def test_theme_toggle_names_current_theme():
    assert "`Change theme (now ${now})`" in APPEARANCE
    # i18n must not clobber the dynamic label after sign-in.
    toggle = INDEX[INDEX.index("data-theme-toggle"):]
    assert "data-i18n-aria" not in toggle[:toggle.index(">")]
    # Language/label changes re-apply it after i18n runs.
    assert "'colourVision', 'language', 'labelOverrides'" in APPEARANCE
