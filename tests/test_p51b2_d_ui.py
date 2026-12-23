"""P51B2-D UI premium/customization depth pins.

Audit (1280x900 + 390x844, deep probe + settings probe): overflow 0
everywhere, controls uniform; the settings category switch replaced
content but kept the old scroll position, landing mid-page (the
~0.42 "CLS" delta was that jump). Design-your-Sangam still hid the
message look (bubbles/pictures/times), welcome look, tab-bar look,
code theme and every message-box button toggle in scattered rows,
and saved themes left those behind on apply.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAVED = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").read_text(encoding="utf-8")
SERVER = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")
STUDIO = (ROOT / "mainfiles/frontend/js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
PAGE = (ROOT / "mainfiles/frontend/js/features/settings/settings_page.js").read_text(encoding="utf-8")

COMPOSER_TOGGLES = (
    "composerShowAttach", "composerShowSources", "composerShowMode",
    "composerShowTools", "composerShowTune", "composerShowBackground",
    "composerShowTemporary", "composerShowActivity",
    "composerShowTokenCounter",
)
LOOK_BOOLEANS = (
    "assistantBubble", "showMessageAvatars", "showMessageTimes",
    "welcomeGreeting", "welcomeShloka", "sidebarStartsOpen",
) + COMPOSER_TOGGLES


def test_settings_category_switch_starts_at_top():
    # Category + sub-nav switches reset the settings scroller(s);
    # deep links to a section still scroll to that section instead.
    assert "resetSettingsScroll" in PAGE
    show = PAGE.split("function showCategory")[1].split("function sectionResult")[0]
    assert "if (!sectionId)" in show and "resetSettingsScroll()" in show
    chip = PAGE.split("chip.addEventListener('click'")[1][:400]
    assert "resetSettingsScroll()" in chip


def test_design_groups_carry_message_welcome_and_box_buttons():
    for key in ("chatBubble", "showMessageAvatars",
                "showMessageTimes", "welcomeArt", "welcomeGreeting",
                "welcomeShloka", "sidebarStartsOpen",
                "codeTheme") + COMPOSER_TOGGLES:
        assert f"['{key}'" in STUDIO, key
    assert "getSetting('tabBarStyle')" in STUDIO  # P51B89-C: own picture control
    # Transparent-output law (P51B3-D): replies stay on the background;
    # the dead "In a bubble" choice was removed, the note stays.
    assert "In a bubble" not in STUDIO
    assert "no white box, no black box" in STUDIO


def test_design_groups_rerender_when_new_keys_change_elsewhere():
    # P51B4-D: sync list derives from LOOK_KEYS (hand copy missed keys).
    listener = STUDIO.rsplit("sangam:settings-changed", 1)[1]
    assert "LOOK_KEYS.includes(key)" in listener
    listener = SAVED if "SAVED" in globals() else listener
    for key in ("chatBubble", "welcomeArt",
                "composerShowAttach", "codeTheme"):
        assert key in listener, key  # in LOOK_KEYS, so it syncs


def test_saved_look_captures_message_welcome_and_box_buttons():
    assert "welcomeArt:" in SAVED and '"welcomeArt"' in SERVER
    for key in LOOK_BOOLEANS:
        assert key in SAVED, key
        assert f'"{key}"' in SERVER, key
