"""P51B11-C pins: top banners, RTL panel divider, whole-look escape.

Geometry proven by tests/e2e/probe_p51b11_c_ui.py (Chromium
1280x900 / 390x844 / 320x700, real backend): before — an
announcement banner sat in flow before the 100dvh shell, so the
shell bottom was 937 on a 900px screen, Send's bottom 871 on an
844px phone and 745 on a 700px phone; banner+offline pushed the
shell to 974/962/838; the phone top bar is 55px, not the assumed
52, so even type-extreme overflowed (shell bottom 855/844); the
banner dismiss target was 23x18. In Urdu/Arabic the side-panel
divider drag ran backwards on both panel sides (mouse +80px moved
the divider -80px; ArrowRight moved it 500->480). chatDirection
escaped the whole look (Paper read Current with messages flipped
RTL, saved themes dropped it) and Reset design left the
announcement banner behind. After — shell bottom equals the screen
in every banner/offline/top-bar/type-extreme combination, Send and
mic stay on-screen, dismiss is 40px desktop / 44px phone, divider
drag and arrows follow the mouse/arrow in LTR and RTL on both
panel sides, Paper resets message direction and only then reads
Current, Reset design clears the banner. Default held exactly
(Send right 1156/375/309, shell 0..900, overflow 0, contrast
clean, 0 page errors).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("P51B11-C:"):]
TABS = (FE / "js" / "features" / "tabs" / "tabs.js").read_text(
    encoding="utf-8")
SAVED = (FE / "js" / "shared" / "saved_themes.js").read_text(
    encoding="utf-8")
TOKENS = (FE / "js" / "features" / "settings" / "theme_tokens.js").read_text(
    encoding="utf-8")
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.schema_migration import _is_valid_look  # noqa: E402


def test_shell_takes_exactly_the_space_top_bars_leave():
    assert "body{display:flex;flex-direction:column}" in BLOCK
    assert ".app-shell{flex:1 1 auto;min-height:0;height:auto}" in BLOCK
    assert ".announcement-banner,.offline-banner,.lan-banner," \
        ".mobile-topbar{flex:none}" in BLOCK
    # Print keeps the old block flow.
    assert "@media print{body{display:block}}" in BLOCK


def test_banner_dismiss_is_a_real_target():
    assert ".announcement-banner button{min-width:40px;" \
        "min-height:40px}" in BLOCK
    assert "@media (max-width:640px){.announcement-banner button" \
        "{min-width:44px;min-height:44px}}" in BLOCK


def test_panel_divider_uses_physical_side_in_rtl():
    assert "const panelPhysicallyLeft = () => (panelSide() === 'left')" in TABS
    assert "!== (document.documentElement.dir === 'rtl');" in TABS
    assert TABS.count(
        "apply(panelPhysicallyLeft() ? fromStart : 100 - fromStart") == 2
    assert "const towardPanel = panelPhysicallyLeft() ? -1 : 1;" in TABS


def test_chat_direction_is_whole_look_both_sides():
    assert "chatDirection: ['auto', 'ltr', 'rtl']," in SAVED
    assert _is_valid_look({"chatDirection": "rtl"})
    assert _is_valid_look({"chatDirection": "auto"})
    assert not _is_valid_look({"chatDirection": "sideways"})
    # One-place Design control beside the other message choices.
    assert "['chatDirection', 'Message direction'" in TOKENS


def test_reset_design_clears_announcement_banner():
    assert "'announcementBanner', 'announcementBannerType'," in TOKENS
    assert "announcement banner, motion and comfort" in TOKENS
    # The banner words are the user's own: never exported in a look.
    # P51B18-C: its colour (announcementBannerType) is pure style
    # and does ride in the look.
    assert "announcementBanner:" not in SAVED
    assert "announcementBannerType:" in SAVED
