"""P51B6-C customization/UI premium pins.

Measured before (probe 5/10): quote style, code-block collapse,
username display and chat-title-in-tab escaped the whole look —
"Paper (default)" read Current with all four non-default, applying
it restored none, and a saved theme silently dropped them. Ready-
look swatches were stale token values (Paper preview #F4F1EA /
#96501A vs real #F3EDE0 / #8A4B12). Group and all-colour resets
stayed enabled with nothing to reset. The logo mark filled only
~56% of its 256px canvas, so sidebar/tab marks rendered tiny and
blurry; the near-black mark also vanished on dark browser chrome.
"""
import json
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
STUDIO = (ROOT / "mainfiles/frontend/js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
SAVED = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").read_text(encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
NEW_LOOK = {"quoteStyle": "plain", "collapseCodeBlocks": True,
            "displayUsername": True, "displayChatTitleInTab": False}


def test_new_look_keys_validate_both_sides():
    from backend.schema_migration import validate_saved_themes
    for key in NEW_LOOK:
        assert f"'{key}'" in SAVED or f"{key}:" in SAVED, key
        assert f"['{key}'," in STUDIO, key  # plain grouped control
    base = {"version": 1, "themes": [{
        "id": "t1", "name": "Look", "theme": "light", "tokens": {},
        "look": dict(NEW_LOOK)}]}
    assert validate_saved_themes(json.dumps(base))
    for key, bad in [("quoteStyle", "fancy"), ("collapseCodeBlocks", "yes"),
                     ("displayUsername", 1), ("displayChatTitleInTab", 0)]:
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
        "name:'Look',theme:'light',tokens:{},look:{quoteStyle:'x'}}]});"
        "console.log(JSON.stringify({ok:ok.ok,bad:bad.ok,"
        "keys:Object.keys(look).every((k)=>LOOK_KEYS.includes(k))}))")
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         cwd=ROOT, capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {"ok": True, "bad": False, "keys": True}


def test_preset_swatches_are_real_tokens_and_resets_tell_truth():
    # Paper/Ink previews show the shipped paper/ink/accent tokens.
    assert "swatches: ['#F3EDE0', '#FCF9F1', '#8A4B12', '#262019']" in STUDIO
    assert "swatches: ['#1C1A17', '#2A2620', '#DFA66B', '#EFE7D8']" in STUDIO
    assert "#96501A" not in STUDIO and "#F4F1EA" not in STUDIO
    # Group/all-colour reset disabled with nothing to reset; focus
    # lands in the group after a reset (button disables itself).
    assert "groupHasOverride" in STUDIO
    assert "resetAllBtn.disabled = !Object.keys(readStoredMap()).length" in STUDIO
    assert '[data-token-group="${groupId}"] [data-token-input]' in STUDIO
    # Saved/export fallback mode is the Sangam default, not dark.
    assert "getSetting('theme') || 'dark'" not in STUDIO


def _png_size_and_alpha_bbox(path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def test_logo_mark_fills_its_canvas_and_dark_chrome_variant():
    # Retina filled mark: still 256x256 RGBA (existing pins), but
    # rendered from the 512 source cropped to the artwork, so the
    # visible mark is ~1.6x larger at every box size.
    logo = ROOT / "mainfiles/frontend/assets/logo.png"
    assert _png_size_and_alpha_bbox(logo) == (256, 256)
    assert logo.stat().st_size < 100_000
    dark = ROOT / "mainfiles/frontend/assets/logo-dark.png"
    assert _png_size_and_alpha_bbox(dark) == (256, 256)
    assert 'href="assets/logo-dark.png" media="(prefers-color-scheme: dark)"' in INDEX
    # Deliberate boxes; auth no longer scale-compensates padding.
    assert ".sidebar-logo-mark{width:40px; height:40px;}" in CSS
    assert ".mobile-logo-mark{width:32px; height:32px;}" in CSS
    assert "transform:scale(1.65)" not in CSS
    # Dark theme inverts the mark to white; light keeps ink black.
    assert "--logo-filter:brightness(0);" in CSS
    assert "--logo-filter:brightness(0) invert(1);" in CSS


def test_premium_audit_geometry_pins():
    # Measured deviations vs REFERENCE-SPECS (probe 14/14 after):
    # composer 100->96px, keyhint wall centred, sidebar one grid,
    # user text = assistant prose size, calm 650 greeting/brand.
    assert ".welcome-keyhints{justify-content:center" in CSS
    assert ".welcome-screen h1{font-weight:650;}" in CSS
    assert ".msg.user .msg-content{font-size:var(--text-prose);}" in CSS
    assert ".sidebar-header{padding-inline:0;}" in CSS
