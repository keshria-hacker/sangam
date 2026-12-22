"""P51B95-C: Settings + Design usability beyond search.

Measured at base (probe_p51b95_c_settings audit, 1280x900 +
390x844): saved themes never showed Current; Paper read Current
with a custom banner/message-box words set (applying cleared
neither); Reset colours dropped focus to <body>; the settings
search-clear button was 36x36 on desktop; Design segment names
repeated bare ("Show (1 of 14)"); the Mode control read "Look"
while search calls it Theme. Everything else measured clean:
46 category/group views overflow 0, targets >=40, names present,
Tab focus visible, reset design truly resets.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
TOKENS = (FE / "js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
SURFACES = (FE / "css/surfaces.css").read_text(encoding="utf-8")


def test_saved_theme_current_is_honest():
    assert "function savedThemeIsCurrent(theme)" in TOKENS
    assert "savedThemeIsCurrent(theme) ? '<span class=\"kn-chip\">Current</span>'" in TOKENS
    # Presence rule mirrors apply: absent accent/tabBar/look says nothing.
    assert "theme.accent === undefined" in TOKENS
    assert "theme.tabBar === undefined" in TOKENS
    assert "theme.look === undefined" in TOKENS
    # Own CSS on / banner / placeholder set: screen is not the look.
    body = TOKENS.split("function savedThemeIsCurrent")[1].split("function renderSavedThemes")[0]
    assert "!getSetting('customCssEnabled')" in body
    assert "!getSetting('announcementBanner')" in body
    assert "!getSetting('composerPlaceholder')" in body


def test_preset_current_excludes_uncleared_words():
    body = TOKENS.split("function presetIsCurrent")[1].split("function renderPresetGallery")[0]
    assert "!getSetting('announcementBanner')" in body
    assert "!getSetting('composerPlaceholder')" in body
    # The hint says the words stay yours (apply does not clear them).
    assert "your banner and message-box words" in TOKENS
    assert "Your banner, message-box words, background image link" in TOKENS
    # Changing them elsewhere re-renders so Current cannot go stale.
    assert "'announcementBanner', 'composerPlaceholder'" in TOKENS


def test_reset_colours_focus_lands():
    tail = TOKENS.split("Theme tokens reset to preset")[1][:400]
    assert "wrap.querySelector('[data-appearance-reset-all]')?.focus()" in tail


def test_checkbox_label_tap_target_40():
    assert '.sp-page fieldset label:has(> input[type="checkbox"])' in SURFACES
    assert ".sp-page label.settings-check" in SURFACES


def test_search_clear_tap_target_40():
    rule = SURFACES.split(".sp-search-clear{")[1].split("}")[0]
    assert "width:40px;height:40px" in rule


def test_segment_names_and_theme_label():
    assert 'aria-label="${escapeHtml(`${label} ${name}: ${l}`)}"' in TOKENS
    assert "['theme', 'Theme'," in TOKENS
    assert "['theme', 'Look'," not in TOKENS
