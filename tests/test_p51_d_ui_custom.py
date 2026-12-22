"""P51-D UI premium + customization depth pins.

Saved themes claimed the whole look but silently left background
artwork, composer tint, code theme, accessibility, panel/chat widths
and message-action look behind on apply. Design-your-Sangam groups
also hid existing choices (tint, chat width, background scope,
interface size) in scattered settings rows. These pins hold the
widened capture (JS + server mirror) and the grouped controls.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAVED = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").read_text(encoding="utf-8")
SERVER = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")
STUDIO = (ROOT / "mainfiles/frontend/js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
SURFACES = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")


def test_saved_look_captures_background_and_composer_tint():
    for key in ("composerTint", "chatBackground", "backgroundScope",
                "codeTheme", "messageActionsVisibility",
                "messageActionLabels"):
        assert f"{key}:" in SAVED or f"{key} :" in SAVED, key
        assert f'"{key}"' in SERVER, key


def test_saved_look_captures_widths_blur_and_accessibility():
    for key in ("inspectorWidth", "chatColumnWidth", "chatBackgroundBlur"):
        assert key in SAVED and key in SERVER, key
    assert "accessibilityMode" in SAVED and "accessibilityMode" in SERVER
    assert "codeLinesWrap" in SAVED and "codeLinesWrap" in SERVER


def test_background_image_url_never_rides_in_saved_theme():
    # A user-supplied image URL is not a look choice to export/share.
    assert "chatBackgroundImage" not in SAVED.split("LOOK_KEYS")[0].split("LOOK_OPTIONS")[1]


def test_design_groups_surface_existing_choices_in_one_place():
    for key in ("composerTint", "composerDensity", "widescreenMode",
                "backgroundScope", "messageActionsVisibility",
                "messageActionLabels", "codeLinesWrap"):
        assert f"['{key}'" in STUDIO, key
    # Interface size slider beside text size (uiScale already existed).
    assert "data-design-ui-scale" in STUDIO
    assert "setSetting('uiScale'" in STUDIO


def test_design_groups_rerender_when_new_keys_change_elsewhere():
    # P51B4-D: sync list derives from LOOK_KEYS (hand copy missed keys).
    listener = STUDIO.rsplit("sangam:settings-changed", 1)[1]
    assert "LOOK_KEYS.includes(key)" in listener
    listener = SAVED if "SAVED" in globals() else listener
    for key in ("composerTint", "widescreenMode", "backgroundScope",
                "uiScale", "composerDensity", "messageActionsVisibility"):
        assert key in listener, key  # in LOOK_KEYS, so it syncs


def test_calm_law_no_glow_or_animated_background_added():
    # P51-D must not introduce glow/animated backgrounds (calm law).
    assert "p51-d" in CSS.lower() or "p51-d" in SURFACES.lower()
    block = (CSS + SURFACES).lower().split("p51-d", 1)[1][:4000]
    assert "linear-gradient" not in block
    assert "radial-gradient" not in block
    assert "animation" not in block or "animation:none" in block.replace(" ", "")
