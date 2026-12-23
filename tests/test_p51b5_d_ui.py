"""P51B5-D customization/UI premium pins.

Measured before (probe 5/7): fade-streaming, Home recent count,
chat hover previews, floating selection actions and the selected-
tools picker escaped the whole look — "Paper (default)" read
Current/aria-pressed=true with all five non-default, applying it
restored none, and a saved theme silently dropped them. Custom CSS
stayed on through preset and saved-theme apply, overriding the
"whole look" while it claimed Current. "Reset design" used a
hand-kept key list that missed every later look key.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
STUDIO = (ROOT / "mainfiles/frontend/js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
SAVED = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").read_text(encoding="utf-8")
NEW_LOOK = {"fadeStreamingText": True, "homeRecentChats": "8",
            "chatHoverPreviews": False, "floatingQuickActions": False,
            "showInputSelections": False}


def test_new_look_keys_validate_both_sides():
    from backend.schema_migration import validate_saved_themes
    for key in NEW_LOOK:
        assert f"'{key}'" in SAVED or f"{key}:" in SAVED, key
    base = {"version": 1, "themes": [{
        "id": "t1", "name": "Look", "theme": "light", "tokens": {},
        "look": dict(NEW_LOOK)}]}
    assert validate_saved_themes(json.dumps(base))
    for key, bad in [("fadeStreamingText", "yes"), ("homeRecentChats", "4"),
                     ("homeRecentChats", 8), ("chatHoverPreviews", 0),
                     ("customCss", "body{}"), ("customCssEnabled", True)]:
        theme = json.loads(json.dumps(base))
        theme["themes"][0]["look"][key] = bad
        assert not validate_saved_themes(json.dumps(theme)), (key, bad)
    script = (
        "import {validateSavedThemes, LOOK_KEYS} "
        "from './mainfiles/frontend/js/shared/saved_themes.js';"
        f"const look = {json.dumps(NEW_LOOK)};"
        "const ok = validateSavedThemes({version:1,themes:[{id:'t1',"
        "name:'Look',theme:'light',tokens:{},look}]});"
        "const bad = validateSavedThemes({version:1,themes:[{id:'t1',"
        "name:'Look',theme:'light',tokens:{},look:{customCss:'x'}}]});"
        "console.log(JSON.stringify({ok:ok.ok,bad:bad.ok,"
        "keys:Object.keys(look).every((k)=>LOOK_KEYS.includes(k))}))")
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         cwd=ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {"ok": True, "bad": False, "keys": True}


def test_custom_css_never_overrides_whole_look_claim():
    # Preset Current requires own CSS off; preset + saved apply turn
    # it off (text kept — customCss itself is never written there).
    assert "&& !getSetting('customCssEnabled')" in STUDIO
    assert STUDIO.count("setSetting('customCssEnabled', false)") == 2
    assert "setSetting('customCss'," not in STUDIO
    assert "'customCssEnabled'" in STUDIO.split("LOOK_KEYS.includes(key)")[1][:300]  # sync re-render


def test_reset_derives_from_look_keys_and_groups_cover_new_keys():
    assert "[...new Set([...LOOK_KEYS," in STUDIO
    for key in NEW_LOOK:
        assert f"['{key}'," in STUDIO, key  # plain grouped control
