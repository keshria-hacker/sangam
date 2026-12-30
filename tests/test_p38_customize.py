"""P38-CUSTOMIZE — plain-language customization gaps closed end-to-end.

New per-user settings (line height, corner style, heading font, sidebar
width/open, message times/avatars, welcome shloka) and 8 newly
overridable Theme Studio colour tokens, with AA contrast-pair warnings
for the new text-bearing surfaces. Failing-first: none of these keys or
tokens exist on the base.
"""
from __future__ import annotations

import json
import re
import subprocess
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_JS = (ROOT / "mainfiles/frontend/js/shared/settings_schema.js").read_text(encoding="utf-8")
TOKENS_JS = (ROOT / "mainfiles/frontend/js/shared/theme_tokens.js").read_text(encoding="utf-8")
SAVED_JS = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").read_text(encoding="utf-8")
APPEARANCE_JS = (ROOT / "mainfiles/frontend/js/features/settings/appearance.js").read_text(encoding="utf-8")
SIDEBAR_JS = (ROOT / "mainfiles/frontend/js/features/sidebar/sidebar.js").read_text(encoding="utf-8")
WELCOME_JS = (ROOT / "mainfiles/frontend/js/features/auth/welcome.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")

NEW_SETTINGS = {
    "lineHeight": ("select", "comfortable"),
    "cornerStyle": ("select", "soft"),
    "displayFontFamily": ("string", ""),
    "sidebarWidth": ("number", 280),
    "sidebarStartsOpen": ("boolean", True),
    "showMessageTimes": ("boolean", False),
    "showMessageAvatars": ("boolean", False),
    "welcomeShloka": ("boolean", True),
}

NEW_TOKENS = [
    "--input-bg", "--user-bubble", "--composer-bg", "--glass-bg",
    "--focus-ring", "--scrollbar", "--danger-strong", "--on-danger",
]


def _schema_entry(key: str) -> str:
    m = re.search(r"\{ key: '" + key + r"'.*?\},\n", SCHEMA_JS, re.S)
    assert m, f"setting {key} missing from settings_schema.js"
    return m.group(0)


def test_new_settings_in_schema_with_plain_labels_and_defaults():
    for key, (kind, _default) in NEW_SETTINGS.items():
        entry = _schema_entry(key)
        assert f"type: '{kind}'" in entry, key
        assert "label:" in entry and "description:" in entry, key
        assert "category:" in entry, key
    # Bounded numbers/selects so a bad value can never break layout.
    assert "min: 220, max: 420" in _schema_entry("sidebarWidth")
    for opt in ("compact", "comfortable", "roomy", "extra"):
        assert f"v: '{opt}'" in _schema_entry("lineHeight")
    for opt in ("sharp", "soft", "round"):
        assert f"v: '{opt}'" in _schema_entry("cornerStyle")


def test_backend_table_mirrors_new_settings_and_validates():
    from backend.schema_migration import migrate_settings, validate_setting_value

    assert validate_setting_value("lineHeight", "roomy")
    assert not validate_setting_value("lineHeight", "huge")
    assert validate_setting_value("cornerStyle", "sharp")
    assert not validate_setting_value("cornerStyle", "blobby")
    assert validate_setting_value("sidebarWidth", 320)
    assert not validate_setting_value("sidebarWidth", 100)
    assert not validate_setting_value("sidebarWidth", 999)
    assert not validate_setting_value("sidebarWidth", True)
    assert validate_setting_value("sidebarStartsOpen", False)
    assert validate_setting_value("showMessageTimes", False)
    assert validate_setting_value("showMessageAvatars", False)
    assert validate_setting_value("welcomeShloka", False)
    assert validate_setting_value("displayFontFamily", "Georgia")
    migrated, report = migrate_settings({"sidebarWidth": 9999, "lineHeight": "roomy"})
    assert migrated["sidebarWidth"] == 280  # reset to default, never stored broken
    assert migrated["lineHeight"] == "roomy"
    assert "sidebarWidth" in report["reset_keys"]


def test_new_theme_tokens_overridable_js_and_backend():
    from backend.schema_migration import validate_custom_theme_tokens, validate_saved_themes

    for token in NEW_TOKENS:
        assert f"name: '{token}'" in TOKENS_JS, token
        # Every new token must exist in both theme blocks of the CSS.
        assert CSS.count(token + ":") >= 2, token
    full = dict.fromkeys(NEW_TOKENS, "#123456")
    assert validate_custom_theme_tokens(json.dumps(full))
    assert validate_saved_themes(json.dumps({
        "version": 1,
        "themes": [{"id": "t1", "name": "Mine", "theme": "light", "tokens": full}],
    }))
    assert not validate_custom_theme_tokens(json.dumps({"--input-bg": "red"}))


def test_token_count_is_50():
    # P51B6-C: FIX11-UI added --border-control (field boundary) as
    # the 50th token; this pin and docs/DESIGN.md still said 49.
    names = re.findall(r"\{ name: '(--[a-z0-9-]+)'", TOKENS_JS)
    assert len(names) == 50
    assert len(set(names)) == 50
    assert "--border-control" in names


def test_contrast_pairs_cover_new_text_surfaces():
    """AA guard: text on input/bubble/composer and on-danger pairs warn."""
    url = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").as_uri()
    script = textwrap.dedent(f"""
        import {{ checkThemeContrastPairs }} from {json.dumps(url)};
        const bad = checkThemeContrastPairs({{
          textPrimary: '#FFFFFF', inputBg: '#FFFFFF', userBubble: '#FEFEFE',
          composerBg: '#FFFFFF', dangerStrong: '#FFFFFF', onDanger: '#FFFFFF',
          focusRing: '#FFFFFF', bgBase: '#FFFFFF',
        }});
        const good = checkThemeContrastPairs({{
          textPrimary: '#262019', inputBg: '#FCF9F1', userBubble: '#EDE3CF',
          composerBg: '#FCF9F1', dangerStrong: '#A63636', onDanger: '#FFF9F8',
          focusRing: '#8A4B12', bgBase: '#F3EDE0',
        }});
        console.log(JSON.stringify({{bad, good}}));
    """)
    out = json.loads(subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    bad = {p["pair"]: p for p in out["bad"]}
    for pair in ("input-text", "bubble-text", "composer-text", "danger-text", "focus-ring"):
        assert pair in bad, pair
        assert bad[pair]["passes"] is False, pair
    good = {p["pair"]: p for p in out["good"]}
    for pair in ("input-text", "bubble-text", "composer-text", "danger-text", "focus-ring"):
        assert good[pair]["passes"] is True, (pair, good[pair])


def test_appearance_applies_new_settings_live():
    # Line height + corner style are CSS presets keyed by the
    # data-pref attrs appearance sets (P51B21-C, so they paint
    # first); an explicit radius token inline on :root still wins.
    assert 'body[data-pref-line-height="extra"]' in CSS
    assert 'html:has(>body[data-pref-corner-style="round"])' in CSS
    assert "displayFontFamily" in APPEARANCE_JS and "--font-display" in APPEARANCE_JS
    assert "line-height:var(--line-height" in CSS.replace(" ", "")
    # Message times/avatars hide via the data-pref attributes appearance sets.
    assert 'body[data-pref-show-message-times="false"] .msg-time' in CSS
    assert 'body[data-pref-show-message-avatars="false"] .msg-avatar' in CSS


def test_sidebar_layout_is_per_user_setting_with_legacy_fallback():
    # Width/open persist per user (server setting), drag/keyboard writes it,
    # and the old device-only localStorage value is the one-time fallback.
    assert "sidebarWidth" in SIDEBAR_JS and "sidebarStartsOpen" in SIDEBAR_JS
    assert "setSetting" in SIDEBAR_JS
    assert "sangam-sidebar-layout" in SIDEBAR_JS  # legacy fallback kept


def test_welcome_shloka_separately_switchable():
    assert "welcomeShloka" in WELCOME_JS
    assert "sangam:welcome-shloka" in WELCOME_JS
