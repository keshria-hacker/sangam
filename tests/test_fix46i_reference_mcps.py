"""FIX46-I pins: Design Skills Part 07 design MCPs reference toolkit.

Mechanism-only adaptations in lazy surfaces.css (first load
untouched); record in docs/planning/fix46/. No upstream code,
assets, names or branding inside Sangam UI; no external
icon/font/animation service is called from the frontend.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SURF = (FE / "css/surfaces.css").read_text(encoding="utf-8")
SECTION = SURF[SURF.index("/* FIX46-I reference mechanisms"):]


def _frontend_text():
    for path in FE.rglob("*"):
        if path.suffix in (".css", ".js", ".html") and \
                "vendor" not in path.parts:
            yield path, path.read_text(errors="ignore", encoding="utf-8")


def test_icon_optical_box_one_family():
    assert ".icon-btn .fa-solid,.icon-btn .fa-regular," \
        ".icon-btn .fa-brands{" in SECTION
    assert "width:1em;text-align:center;flex:none;" in SECTION


def test_honest_type_no_faux_weight():
    assert "body{font-synthesis:none;font-optical-sizing:auto;}" \
        in SECTION


def test_looping_marks_stop_under_reduced_motion():
    assert "@media (prefers-reduced-motion:reduce){" in SECTION
    assert "body[data-reduce-motion] .spinner-ring," in SECTION
    assert ".welcome-flame,.stream-cursor,.icon-btn.recording{" \
        in SECTION


def test_no_reference_branding_or_external_asset_calls():
    names = ("lottiefiles", "recraft", "omakase", "fgdesigners",
             "iconify", "svgrepo", "icogenie", "font-lab", "unslop",
             "design.googleapis")
    for path, text in _frontend_text():
        low = text.lower()
        for name in names:
            assert name not in low, (name, path)


def test_anti_slop_design_law_holds():
    # DESIGN.md: no purple/indigo gradients, gradient text or glow.
    for path, text in _frontend_text():
        if path.suffix != ".css":
            continue
        low = text.lower()
        compact = low.replace(" ", "")
        # SLOP-08 waiver (scripts/design-slop-waivers.json): the
        # token-derived Thinking headline shimmer is a deliberate
        # live-status signal, not decorative gradient text. Only
        # that one waived rule is exempt; any other gradient
        # text still fails.
        compact = re.sub(
            r"background-size:200%100%;-webkit-background-clip:text;"
            r"\s*background-clip:text;color:transparent;",
            "", compact, count=1)
        assert "background-clip:text" not in compact, path
        for grad in re.findall(r"linear-gradient\([^)]*\)", low):
            assert not re.search(
                r"#(7c3aed|8b5cf6|6366f1|4f46e5|a855f7)|purple|indigo"
                r"|violet", grad), (grad, path)


def test_emoji_never_ui_chrome():
    # Emoji are user content (the composer's picker list), never
    # icons/labels in chrome (DESIGN.md Icons + anti-slop pass).
    emoji = re.compile("[\U0001F300-\U0001FAFF]")
    for path, text in _frontend_text():
        if path.name == "triggers.js":
            continue
        # The avatar field's placeholder shows the user's own emoji
        # choice back to them — user content, not chrome.
        cleaned_text = text.replace('placeholder="🙂"', "")
        assert not emoji.search(cleaned_text), path
