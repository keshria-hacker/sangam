"""P51B4-D customization/UI premium pins.

New defects after batch 3 (dead bubble/reset/presets/focus):
installed-font names escaped the saved look and ready looks, so
"Paper (default)" could read Current while a custom font overrode
it and a saved theme silently dropped the fonts; the studio sync
list was hand-kept and missed chatBackground/fontSize/widths/blur,
so external changes left sliders and "Current" stale; the artwork
picker never followed external background changes (stale
aria-pressed, nothing pressed for gradient/dots/grid/image, alt
text duplicating the button label); token reset focused its own
now-disabled button and saved-theme create/delete dropped focus to
<body>; studio sliders were 32px on desktop under the 40px law.
"""
import json
import subprocess
import sys
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
STUDIO = (ROOT / "mainfiles/frontend/js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
ARTWORK = (ROOT / "mainfiles/frontend/js/features/settings/artwork_section.js").read_text(encoding="utf-8")
SAVED = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def test_custom_fonts_ride_in_saved_look_both_sides():
    from backend.schema_migration import validate_saved_themes
    assert "LOOK_STRING_KEYS" in SAVED
    for key in ("customFontFamily", "displayFontFamily", "monoFontFamily"):
        assert f"'{key}'" in SAVED, key
    base = {"version": 1, "themes": [{
        "id": "t1", "name": "Fonts", "theme": "light", "tokens": {},
        "look": {"customFontFamily": "Georgia",
                 "displayFontFamily": "Verdana",
                 "monoFontFamily": "JetBrains Mono"}}]}
    assert validate_saved_themes(json.dumps(base))
    for bad in ("Georgia; } body{display:none}", "x" * 81, 42, None):
        theme = json.loads(json.dumps(base))
        theme["themes"][0]["look"]["customFontFamily"] = bad
        assert not validate_saved_themes(json.dumps(theme)), bad
    script = (
        "import {validateSavedThemes, LOOK_KEYS} "
        "from './mainfiles/frontend/js/shared/saved_themes.js';"
        "const ok = validateSavedThemes({version:1,themes:[{id:'t1',"
        "name:'Fonts',theme:'light',tokens:{},look:{customFontFamily:'Georgia'}}]});"
        "const bad = validateSavedThemes({version:1,themes:[{id:'t1',"
        "name:'Fonts',theme:'light',tokens:{},look:{customFontFamily:'a;b'}}]});"
        "console.log(JSON.stringify({ok:ok.ok,bad:bad.ok,"
        "keys:['customFontFamily','displayFontFamily','monoFontFamily']"
        ".every((k)=>LOOK_KEYS.includes(k))}))")
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         cwd=ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {"ok": True, "bad": False, "keys": True}


def test_studio_sync_derives_from_look_keys():
    listener = STUDIO.rsplit("sangam:settings-changed", 1)[1]
    assert "LOOK_KEYS.includes(key)" in listener
    # Preset Current also accounts for tab-bar strength, which a
    # ready look resets.
    current = STUDIO.split("function presetIsCurrent")[1].split(
        "function renderPresetGallery")[0]
    assert "tabBarOpacity" in current


def test_artwork_picker_follows_setting():
    assert "sangam:settings-changed" in ARTWORK
    assert "syncPressed" in ARTWORK
    assert "data-artwork-current" in ARTWORK
    for name in ("gradient", "dots", "grid", "image"):
        assert name in ARTWORK
    # The label span names the button; the thumbnail is decorative.
    assert 'alt=""' in ARTWORK


def test_focus_lands_somewhere_real():
    # Token reset disables itself: focus its field, not the button.
    seg = STUDIO.split("querySelectorAll('[data-token-reset]')")[1][:700]
    assert "data-token-input" in seg
    create = STUDIO.split("[data-saved-create]")[1][:1800]
    assert "data-saved-apply=\"${newId}\"" in create
    delete = STUDIO.split("querySelectorAll('[data-saved-delete]')")[1][:1200]
    assert "[data-saved-name]" in delete


def test_studio_sliders_meet_desktop_control_height():
    assert ".sp-custom-section .studio-range{min-height:40px}" in SURFACES
    assert ".sp-custom-section .studio-picker{min-height:40px}" in SURFACES
