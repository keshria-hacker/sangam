"""P51B3-D customization/UI premium pins.

Audit after batch 2 (41 design keys, saved look): reset-to-default
missed six look keys; ready-look presets set only a subset yet
"Paper (default)" claimed the Sangam default and could read Current
while background/welcome/message-box choices differed; the
"Sangam replies: In a bubble" segment wrote a setting nothing reads
(replies are always transparent by law) — a dead control; duplicating
a 64-character theme name always failed validation; re-rendering the
studio dropped keyboard focus to <body>; design segments/studio
buttons were 36px on desktop against the 40px control law.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
STUDIO = (ROOT / "mainfiles/frontend/js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
APPEARANCE = (ROOT / "mainfiles/frontend/js/features/settings/appearance.js").read_text(encoding="utf-8")


def test_reset_design_covers_every_saved_look_key():
    # P51B5-D: reset derives from LOOK_KEYS; the keys live there.
    seg = STUDIO.rsplit("data-appearance-reset-all", 1)[1]
    assert "[...new Set([...LOOK_KEYS," in seg
    saved = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").read_text(encoding="utf-8")
    for key in ("messageActionsVisibility", "messageActionLabels",
                "codeLinesWrap", "assistantBubble", "showMessageAvatars",
                "showMessageTimes"):
        assert key in saved, key


def test_no_dead_assistant_bubble_choice():
    # Nothing consumes assistantBubble (transparent-output law), so the
    # studio must not offer a choice that does nothing.
    assert "getSetting('assistantBubble')" not in APPEARANCE
    assert "['assistantBubble', 'Sangam replies'" not in STUDIO
    assert "In a bubble" not in STUDIO
    assert "no white box, no black box" in STUDIO


def test_presets_are_whole_look_and_current_is_honest():
    assert "function presetLook(preset)" in STUDIO
    assert "LOOK_KEYS" in STUDIO.split("function presetLook")[1].split("}")[0] \
        or "LOOK_KEYS" in STUDIO.split("function presetLook")[1][:600]
    # Comfort choices are the user's, not a look's to switch off.
    assert "accessibilityMode" in STUDIO.split("function presetLook")[1][:600]
    assert "reduceMotion" in STUDIO.split("function presetLook")[1][:600]
    current = STUDIO.split("function presetIsCurrent")[1].split("function renderPresetGallery")[0]
    assert "presetLook(preset)" in current
    assert "tabBarStyle" in current


def test_duplicate_long_name_fits_name_limit():
    dup = STUDIO.split("querySelectorAll('[data-saved-duplicate]')")[1].split("querySelectorAll('[data-saved-export]')")[0]
    assert "MAX_THEME_NAME_LENGTH" in dup or "64" in dup
    assert "slice(0," in dup


def test_studio_rerender_keeps_focus():
    design = STUDIO.split("[data-design-key]")[1][:700]
    assert ".focus()" in design
    assert 'data-theme-preset="${preset.id}"' in STUDIO
    assert '[data-theme-preset="${preset.id}"]' in STUDIO and ".focus()" in STUDIO


def test_design_controls_meet_desktop_control_height():
    assert ".design-control .sg-segment{min-height:40px}" in SURFACES
    assert ".sp-custom-section .btn-sm{min-height:40px}" in SURFACES


def test_export_current_tabbar_opacity_defaults_like_save():
    assert "opacity: Number(getSetting('tabBarOpacity')) || 0" not in STUDIO
