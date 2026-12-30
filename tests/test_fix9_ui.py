"""FIX9-UI pins: 280px/landscape/themes/print/contrast hunt.

Black-box evidence: tests/e2e/probe_fix9_ui.py (36 screens at 280px
fold + 844x390/667x375 landscape touch, focus-obscured Tab walks,
auth validation, toast, RTL, print media, every shipped theme,
prefers-contrast, compact density + smallest font).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
HTML = (FE / "index.html").read_text(encoding="utf-8")


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _lum(hex_color):
    h = hex_color.lstrip("#")
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    channels = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                for c in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _light_token(name):
    light = CSS.split('[data-theme="light"]{', 1)[1].split(
        '[data-theme="dark"]', 1)[0]
    return re.search(rf"{re.escape(name)}:(#[0-9A-Fa-f]{{6}});", light).group(1)


def test_oled_theme_has_readable_tokens():
    # Was: data-theme="oled" set black grounds only; --text-primary and
    # friends exist only in the light/dark blocks, so OLED was
    # undefined-text on true black. It now shares the ink token set.
    assert '[data-theme="dark"],[data-theme="oled"]{' in CSS
    assert ':root[data-theme="oled"]{--bg-base:#000;' in CSS
    appearance = read("js/features/settings/appearance.js")
    assert "effective === 'oled' ? '#000000'" in appearance


def test_prefers_contrast_uses_valid_value():
    # "high" is not a prefers-contrast value; the block never matched.
    assert "@media (prefers-contrast: more)" in CSS
    assert "prefers-contrast: high" not in CSS


def test_light_semantic_and_syntax_tokens_aa_on_sunken_grounds():
    # Measured before: hljs variable 2.91:1, keyword 3.81, comment
    # 4.02 on the code ground; semantic colours 3.5-4.4 on sunken.
    for name in ("--success", "--warning", "--danger", "--info",
                 "--reasoning"):
        assert _contrast(_light_token(name), "#E9DFCB") >= 4.5, name
    for name in ("--hljs-keyword", "--hljs-comment", "--hljs-variable",
                 "--hljs-title", "--hljs-number", "--hljs-string"):
        assert _contrast(_light_token(name), "#F1EAD9") >= 4.5, name


def test_print_is_content_only():
    # RAC-F: the print block lives in the deferred surfaces sheet
    # (its link is media="print" until sign-in flips it to "all").
    surfaces = (FE / "css/surfaces.css").read_text(encoding="utf-8")
    print_block = surfaces.split("@media print{", 1)[1]
    assert ".sidebar,.sidebar-toggle,.sidebar-scrim,.tab-strip" in print_block
    assert "#composer,.toast-container" in print_block
    assert "overflow:visible!important" in print_block
    assert "background:var(--print-paper);color:var(--print-ink)" in print_block


def test_auth_autocomplete_complete():
    assert 'id="authForgotUsername" name="username" autocomplete="username"' in HTML
    assert 'id="authResetToken" autocomplete="off" autocapitalize="none"' in HTML
    assert 'id="authResetConfirm" type="password" autocomplete="new-password"' in HTML


def test_icon_only_controls_carry_title():
    surface = read("js/shared/surface.js")
    assert "function fixIconTitles(root)" in surface
    assert "el.dataset.sgIconTitle = label" in surface  # no stale toggle title
    assert 'id="mobileSidebarToggle" title="Open menu"' in HTML
    assert 'class="toast-close" type="button" title="Dismiss notification"' in read(
        "js/shared/toast.js")


def test_new_tab_links_say_so():
    assert "function fixNewTabNotes(root)" in read("js/shared/surface.js")
    assert "(opens in new tab)" in read("js/shared/markdown.js")
    assert "(opens in new tab)" in read("js/features/chat/message_view.js")
    assert "(opens in new tab)" in read("js/features/inspector/inspector.js")


def test_skip_link_44px_even_compact_small_font():
    # Compact density + smallest font measured the skip link at 37px.
    assert ".skip-link{top:10px;transform:translate(-50%,-300%);min-height:44px;" in CSS
