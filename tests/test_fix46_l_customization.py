"""FIX46-L full customization: one design home, whole-look saved
themes/presets, true reset, calm accents, OLED saved-theme fix."""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.schema_migration import validate_saved_themes, validate_setting_value  # noqa: E402

TT = (ROOT/"mainfiles/frontend/js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
CSS = (ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
ST = (ROOT/"mainfiles/frontend/js/shared/saved_themes.js").read_text(encoding="utf-8")

def _lum(hexv):
    rgb=[int(hexv[i:i+2],16)/255 for i in (1,3,5)]
    rgb=[c/12.92 if c<=0.03928 else ((c+0.055)/1.055)**2.4 for c in rgb]
    return 0.2126*rgb[0]+0.7152*rgb[1]+0.0722*rgb[2]
def _ratio(a,b):
    la,lb=_lum(a),_lum(b)
    return (max(la,lb)+0.05)/(min(la,lb)+0.05)

def test_design_home_groups_every_part():
    assert "Design your Sangam" in TT
    for group in ("Mode","Text","Space & corners","Message box","Bars & panels","Motion & comfort"):
        assert f"['{group}'" in TT
    for key in ("theme","fontFamily","lineHeight","density","cornerStyle","composerSize",
                "composerRadius","sidebarBorder","panelSide","reduceMotion","accessibilityMode"):
        assert f"['{key}'" in TT, key
    assert "data-design-font-size" in TT and "data-design-bg-strength" in TT
    # duplicate quick-mix gone; preview reply transparent, no bubble card
    assert "data-quick-mix" not in TT and "studio-preview-bubble" not in TT
    assert "no white box, no black box" in TT
    assert ".studio-preview-reply{background:transparent" in (ROOT/"mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")  # RAM-F deferred

def test_presets_calm_full_look_mono_first():
    ids=re.findall(r"\{ id: '([\w-]+)'", TT.split("const THEME_PRESETS")[1].split("];")[0])
    assert ids[:2]==["mono","paper-light"] and "reading-room" in ids and "focus-compact" in ids
    assert "look:" in TT and "preset.look" in TT
    assert "replaces the colours you set yourself" in TT  # confirm before destroying custom colours
    assert "(getSetting('accentColor') || getDefault('accentColor')) === preset.accent" in TT  # current check honest

def test_reset_is_actually_everything_design():
    # P51B5-D: reset derives from LOOK_KEYS (+ named extras).
    block=TT.rsplit("data-appearance-reset-all",1)[1]
    assert "[...new Set([...LOOK_KEYS," in block
    saved=(ROOT/"mainfiles/frontend/js/shared/saved_themes.js").read_text(encoding="utf-8")
    for key in ("cornerStyle","lineHeight","uiScale","chatBackground","sidebarWidth","panelSide",
                "composerSize","composerShowAttach","messageSpacing"):
        assert key in saved, key
    for key in ("customCssEnabled","customThemeTokens"):
        assert f"'{key}'" in block, key
    assert "Reset design to Sangam default" in TT

def test_new_accents_aa_both_themes():
    for name in ("leaf","plum","clay"):
        assert validate_setting_value("accentColor", name)
        for theme in ("", '[data-theme="dark"]'):
            m=re.search(rf':root{re.escape(theme)}[^{{]*\[data-accent="{name}"\]{{([^}}]+)}}', CSS)
            if not m:  # dark rule is combined selector
                m=re.search(rf'\[data-theme="dark"\][^{{]*\[data-accent="{name}"\]{{([^}}]+)}}', CSS)
            assert m, (name,theme)
            accent=re.search(r"--accent:(#[0-9A-F]{6})",m.group(1)).group(1)
            on=re.search(r"--on-accent:(#[0-9A-F]{6})",m.group(1)).group(1)
            ground="#F3EDE0" if not theme else "#1C1A17"
            assert _ratio(accent,on)>=4.5,(name,theme,accent,on)
            assert _ratio(accent,ground)>=4.5,(name,theme,accent,ground)

def test_saved_theme_whole_look_and_oled():
    base={"id":"t1","name":"Mine","theme":"oled","tokens":{},"accent":"plum",
          "tabBar":{"style":"tint","opacity":0.5},
          "look":{"density":"roomy","fontSize":16,"reduceMotion":True,"panelSide":"left"}}
    assert validate_saved_themes(json.dumps({"version":1,"themes":[base]}))
    for bad in ({"look":{"density":"huge"}},{"look":{"fontSize":99}},{"look":{"evil":"x"}},
                {"look":{"reduceMotion":"yes"}},{"theme":"neon"}):
        t={**base,**bad}
        assert not validate_saved_themes(json.dumps({"version":1,"themes":[t]})),bad
    assert "'oled'" in ST and "LOOK_KEYS" in ST
    # JS side agrees (node, pure module)
    script=("import {validateSavedThemes} from './mainfiles/frontend/js/shared/saved_themes.js';"
            f"const v=validateSavedThemes({{version:1,themes:[{json.dumps(base)}]}});"
            "console.log(JSON.stringify(v.ok));")
    out=subprocess.run(["node","--input-type=module","-e",script],cwd=ROOT,
                       capture_output=True,text=True,timeout=30, check=False)
    assert out.stdout.strip()=="true", out.stderr
    # capture/apply/duplicate/export carry look
    assert TT.count("look: Object.fromEntries(LOOK_KEYS")>=3
    assert "Object.entries(theme.look)" in TT and "theme.look" in TT
