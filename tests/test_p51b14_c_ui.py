"""P51B14-C: fold-width composer + whole-look/logo held.

Before: the nowrap phone controls row needs 305px (model slot 54 +
six 40px buttons), so at 280/300px Send sat at right=305, clipped
off-screen inside a composer ending at 276/296 — document overflow
still read 0 because the clip hid it. After: at <=311px the row
wraps, mic+Send land right on row two (280px: Send 229..269,
model slot widens 54->98), and the protected 320px layout is
byte-identical (Send 269..309). Probe: probe_p51b14_c_ui 30/30 —
overflow 0 at 280/300/320/390/768/844x390/1024/1280, largest /
smallest / all-buttons / long-banner looks at 320/390/1280,
contrast text>=6.48 and focus>=3.77 in light/dark/oled/contrast
x amber/teal, settings at largest look, logo boxes held.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")
SAVED = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").read_text(
    encoding="utf-8")


def test_fold_width_composer_wraps_send_onscreen():
    block = CSS[CSS.index("P51B14-C:"):]
    assert "@media (max-width:311px)" in block
    assert "flex-wrap:wrap" in block
    assert ".model-selector{flex:1 1 96px}" in block
    assert "#micBtn{margin-inline-start:auto}" in block
    # The nowrap phone row it overrides is still there for >=312px,
    # so the owner-approved 320/390 layouts do not move.
    assert ".composer-controls:has(>[data-format-toggle]){flex-wrap:nowrap;" in CSS


def test_whole_look_completeness_held():
    # 61 look keys ride in a saved theme / ready look; theme, accent,
    # tabBar and tokens ride in their own fields. No new escape:
    # remaining appearance/chat keys are words, behaviour, opening
    # choices, picker contents, or the recorded custom-CSS exception.
    options = SAVED[SAVED.index("export const LOOK_OPTIONS"):
                    SAVED.index("export const LOOK_NUMBER_RANGES")]
    numbers = SAVED[SAVED.index("export const LOOK_NUMBER_RANGES"):
                    SAVED.index("export const LOOK_BOOLEAN_KEYS")]
    booleans = SAVED[SAVED.index("export const LOOK_BOOLEAN_KEYS"):
                     SAVED.index("export const LOOK_STRING_KEYS")]
    strings = SAVED[SAVED.index("export const LOOK_STRING_KEYS"):
                    SAVED.index("export const LOOK_KEYS")]
    count = (len(re.findall(r"^  \w+:", options, re.M))
             + len(re.findall(r"\w+: \[", numbers))
             + len(re.findall(r"'(\w+)'", booleans))
             + len(re.findall(r"'(\w+)'", strings)))
    assert count == 62, count  # P51B18-C: +announcementBannerType
    for key in ("chatDirection", "composerShowTokenCounter",
                "sidebarWidth", "chatColumnWidth", "customFontFamily"):
        assert key in SAVED


def test_taskbar_logo_surfaces_held():
    # Owner pick held: current detailed mark, enlarged inner logo.
    manifest = json.loads(
        (ROOT / "mainfiles/frontend/manifest.json")
        .read_text(encoding="utf-8"))
    any512 = [i for i in manifest["icons"]
              if i["sizes"] == "512x512" and i["purpose"] == "any"]
    assert any512 and any512[0]["src"] == "assets/icon-512-tile.png"
    gen = (ROOT / "desktop/make_icon.py").read_text(encoding="utf-8")
    assert "16: (0.97, 0.15, 0.48, 100)" in gen
    assert "(0.96, 0.0, 1.0)" in gen
