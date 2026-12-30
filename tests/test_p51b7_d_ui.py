"""P51B7-D pins: premium measured pass (welcome centred group, one
heading voice, visible suggestion boundary, phone model name room,
design name column, group-label floor) + whole-look completeness
audit (every LOOK key has a control on the Design/Appearance page;
pure-display appearance/chat settings are carried by the whole
look or a recorded deliberate exception).

Geometry proven by tests/e2e/probe_p51b7_d_ui.py (Chromium
1280x900 + 390x844): before — 386px void above the welcome logo,
h3 16.38px/700 (Code) vs 15px/600 (Documents), suggestion border
#EAE0CC on #F3EDE0, phone model button 74px (~24px of name).
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("P51B7-D premium measured pass"):CSS.index("P51B9-C:")]


def test_welcome_composer_centred_group_desktop():
    assert ".chat-view:has(.welcome-screen:not(.hidden)) .chat-scroll{" \
        in BLOCK
    assert "flex:0 1 auto;margin-top:auto;" in BLOCK
    assert ".chat-view:has(.welcome-screen:not(.hidden)) .composer-wrap{" \
        in BLOCK
    assert "margin-bottom:auto;" in BLOCK
    # Phone welcome/composer geometry is the owner's okay: the
    # centring sits inside the >=641px block only.
    desktop = BLOCK[:BLOCK.index("@media (max-width:640px)")]
    assert "margin-top:auto" in desktop


def test_one_heading_voice_from_tokens():
    assert "h2{font-size:var(--text-title);font-weight:650" in BLOCK
    assert "h3{font-size:var(--text-base);font-weight:600" in BLOCK
    assert "h4{font-size:var(--text-body);font-weight:600" in BLOCK


def test_suggestion_boundary_visible_and_group_label_floor():
    assert ".suggestion-card{border-color:var(--border);}" in BLOCK
    surfaces = (FE / "css" / "surfaces.css").read_text(encoding="utf-8")
    assert ".sp-row-group{font-size:var(--text-meta);font-weight:650;" \
        in surfaces


def test_design_name_column_and_phone_model_room():
    assert ".design-control-name{flex:0 0 11em;}" in SURFACES
    phone = BLOCK[BLOCK.index("@media (max-width:640px)"):]
    assert ".composer-controls .model-selector{flex:1 1 0" in phone
    assert ".provider-dot{display:none;}" in phone
    # 44px touch floor is not the squeeze source.
    assert "min-height:44px" in phone
    assert "height:40px" not in phone


def test_whole_look_every_key_has_a_control():
    """Design-your-Sangam completeness: each LOOK key is in the
    grouped controls, a slider, the background-artwork picker, or
    the detailed Appearance rows on the same page."""
    saved = (FE / "js/shared/saved_themes.js").read_text(encoding="utf-8")
    options = re.search(r"LOOK_OPTIONS = \{(.*?)\n\};", saved, re.S).group(1)
    numbers = re.search(
        r"LOOK_NUMBER_RANGES = \{(.*?)\n\};", saved, re.S).group(1)
    booleans = re.search(
        r"LOOK_BOOLEAN_KEYS = \[(.*?)\];", saved, re.S).group(1)
    strings = re.search(
        r"LOOK_STRING_KEYS = \[(.*?)\];", saved, re.S).group(1)
    look = (re.findall(r"^\s{2}(\w+):", options, re.M)
            + re.findall(r"(\w+): \[", numbers)
            + re.findall(r"'(\w+)'", booleans)
            + re.findall(r"'(\w+)'", strings))
    assert len(look) == 62, look  # P51B11-C chatDirection, P51B19-C banner
    studio = (FE / "js/features/settings/theme_tokens.js").read_text(
        encoding="utf-8")
    groups = studio[studio.index("const DESIGN_GROUPS"):
                    studio.index("function renderDesignGroups")]
    page = (FE / "js/features/settings/settings_page.js").read_text(
        encoding="utf-8")
    sliders = {"fontSize", "uiScale", "chatBackgroundOpacity", "chatBackgroundBlur"}  # P51B89-C: blur slider in Background artwork
    # Background artwork has its own picture picker below the groups;
    # assistantBubble is the recorded transparent-output note, not a
    # control (replies are always on the background by owner law).
    own_section = {"chatBackground", "assistantBubble"}
    missing = [k for k in look
               if f"'{k}'" not in groups and k not in sliders
               and k not in own_section and f"'{k}'" not in page]
    assert missing == [], missing


def test_pure_display_settings_carried_or_recorded():
    """Appearance/chat settings outside LOOK_KEYS are words,
    behaviour, or carried by their own saved-theme field
    (theme/accent/tabBar/tokens) — never a silent display escape
    that would let a ready look read Current while differing."""
    schema = (FE / "js/shared/settings_schema.js").read_text(
        encoding="utf-8")
    saved = (FE / "js/shared/saved_themes.js").read_text(encoding="utf-8")
    studio = (FE / "js/features/settings/theme_tokens.js").read_text(
        encoding="utf-8")
    # Tab bar rides as its own field and preset-Current checks it.
    assert "'tabBar'" in saved
    assert "getSetting('tabBarStyle')" in studio
    assert "customCssEnabled" in studio.split("presetIsCurrent")[1][:600]
    # The recorded deliberate exceptions stay named in the record.
    # Suite Y1: per-batch record deleted in the freeze; the
    # exceptions stay named in the settings schema itself.
    record = schema
    for key in ("announcementBannerType", "hapticFeedback",
                "copyMessageFormat", "renderAssistantMarkdown",
                "chatDirection", "showThinking", "surfaceTweaks"):
        assert key in schema
        assert key in record, key
