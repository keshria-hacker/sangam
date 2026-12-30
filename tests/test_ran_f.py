"""Round AN lane F — speed/a11y.

Reproduced on the RAM seam tree (CSS cascade audit + python
contrast + settings search words absent from schema/sections/
guides):
- Create doc/sheet/slide toolbar buttons: surfaces.css
  .create-ed-tools .btn-secondary min-height:36px (specificity
  beats the eager coarse .btn-sm/.btn-secondary 44px floors,
  and this sheet loads last) — 36px coarse targets at 390px.
- Disabled text under AA through opacity, beyond the RAM-F set:
  .icon-btn:disabled and .sidebar-search-filter:disabled at
  .7 put secondary/tertiary words at 3.29:1 light / 4.37:1
  dark; the generic disabled rule and tool-tab disabled fields
  at .75 put secondary text on the sunken ground at 3.33:1
  light (.85 still only 4.11:1 — needs .9).
- Settings search dead ends beside honest guides / real homes:
  "cast to tv", "hotspot", "airdrop", "nfc", "roaming",
  "gallery permission", "flashlight" (device-owned);
  "split screen", "picture in picture", "floating window",
  "always on display", "auto rotate", "refresh rate"
  (display-owned); "multiple accounts", "switch account",
  "add account", "date of birth", "gender", "phone number",
  "recovery email" (profile has none of these);
  "read receipts", "typing indicator", "last seen",
  "online status" (single-person, no such switch);
  "upi", "payment method", "coupon", "referral" (no Sangam
  billing); "download folder" / "where downloads go" and
  "default browser" (browser-owned); "guest mode" beside
  temporary chat; "stickers" / "gif" (no sticker switch).
  Rejected after probing: wf-edge-del 28px is an .icon-btn
  (coarse min 44 already), toolbar selects/inputs keep the
  eager tool-tab min-height:44 (height:36 cannot shrink it),
  "calculator"-class words are not settings.
- Colour-blind first paint: RAM-F put the five status colours
  eager, but --danger-strong, --on-danger, the soft/bg
  grounds and --focus-ring still live only in the lazy
  palette, so on a cache miss the offline banner / error
  toast words and focus ring paint default red/green until
  the lazy module arrives.
- Speed: Devices pair card/QR, model-fit, diagrams-section,
  image-ops, Writing Studio/polish, privacy-overview grid
  and builder-steps CSS (~5 KB raw) still sits in eager
  style.css although none can match welcome/login/chat/
  setup; those surfaces open only after sign-in +
  interaction, which flips surfaces.css first. The LAN
  banner and the /pair page card stay eager.
"""
from __future__ import annotations

import gzip
import os
import re
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_create_toolbar_buttons_are_coarse_44px():
    surfaces = _read("css/surfaces.css")
    block = surfaces[surfaces.rindex("RAN-F"):]
    assert "@media (pointer:coarse)" in block
    for selector in (".create-ed-tools .btn-secondary",
                     ".sheet-toolbar .btn-secondary",
                     ".slide-toolbar .btn-secondary",
                     ".slide-block-tools .btn-secondary"):
        assert selector in block, selector
    assert "min-height:44px" in block


def _lum(rgb):
    c = [x / 255 for x in rgb]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
         for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(fg, bg):
    x, y = _lum(fg), _lum(bg)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def _hex(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _effective(text, elem_bg, page, opacity):
    blend = lambda fg, bg: tuple(  # noqa: E731
        opacity * a + (1 - opacity) * b for a, b in zip(fg, bg, strict=True))
    return _ratio(blend(text, page), blend(elem_bg, page))


def _opacity(css: str, selector: str) -> float:
    match = re.search(re.escape(selector) + r"\{[^}]*opacity:([0-9.]+)",
                      css)
    assert match, selector
    return float(match.group(1))


def test_disabled_text_keeps_aa():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    # Secondary/tertiary text is the worst case in each surface.
    cases = [
        (style, ".icon-btn:disabled",
         [("#5C5344", "#F3EDE0", "#F3EDE0"),
          ("#B4AA97", "#1C1A17", "#1C1A17")]),
        (style, ".sidebar-search-filter:disabled",
         [("#5C5344", "#F3EDE0", "#F3EDE0"),
          ("#B4AA97", "#1C1A17", "#1C1A17")]),
        (surfaces,
         "button:disabled,input:disabled,select:disabled,"
         "textarea:disabled",
         [("#5C5344", "#E9DFCB", "#F3EDE0"),
          ("#B4AA97", "#353027", "#1C1A17")]),
        (surfaces, ".tool-tab-body :is(input,select,textarea):disabled",
         [("#5C5344", "#E9DFCB", "#F8F3E8"),
          ("#B4AA97", "#353027", "#23201B")]),
    ]
    for css, selector, grounds in cases:
        opacity = _opacity(css, selector)
        for text, elem_bg, page in grounds:
            assert _effective(_hex(text), _hex(elem_bg),
                              _hex(page), opacity) >= 4.5, \
                (selector, opacity, text, elem_bg)


def test_settings_search_beginner_plain_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("cast tv hotspot airdrop nfc roaming",
                 "gallery photos permission flashlight torch",
                 "split screen picture floating window",
                 "always display auto rotate refresh rate",
                 "multiple accounts switch account add account",
                 "date birth gender phone number recovery email",
                 "read receipts typing indicator last seen",
                 "upi payment method coupon referral",
                 "download folder where downloads",
                 "default browser open links",
                 "guest",
                 "stickers gif"):
        assert term in page, term


_PALETTES = {
    "deuteranopia": {
        "light": ["#0B3D91", "#5C6200", "#A43450", "#7B2D8B",
                  "#00695F"],
        "dark": ["#4DA3FF", "#FFD166", "#FF8A5C", "#C9A8E0",
                 "#5FD4C4"],
    },
    "protanopia": {
        "light": ["#004D5E", "#5C6200", "#A43450", "#6A3FA0",
                  "#0B3D91"],
        "dark": ["#5FD4C4", "#FFE066", "#FF8A5C", "#D0A2F7",
                 "#4DA3FF"],
    },
    "tritanopia": {
        "light": ["#176324", "#78563C", "#7F1D1D", "#923A90",
                  "#5B3A8E"],
        "dark": ["#35BE5C", "#FFB26B", "#FF7D5A", "#E879C6",
                 "#C9A8E0"],
    },
}


def _soft(hex_colour: str) -> str:
    rgb = [int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]
    return f"rgba({','.join(str(x) for x in rgb)},.14)"


def test_colour_vision_full_palette_paints_eagerly():
    style = _read("css/style.css")
    for mode, grounds in _PALETTES.items():
        for ground, colours in grounds.items():
            success, warning, danger, info, reasoning = colours
            if ground == "light":
                match = re.search(
                    r':root\[data-colour-vision="' + mode
                    + r'"\]\{([^}]*)\}', style)
            else:
                match = re.search(
                    r':root\[data-theme="dark"\]\[data-colour-vision="'
                    + mode + r'"\][^{]*\{([^}]*)\}', style)
            assert match, (mode, ground)
            block = match.group(1)
            on_danger = "#FFF9F8" if ground == "light" else "#241A12"
            for decl in (
                    f"--danger-strong:{danger}!important",
                    f"--on-danger:{on_danger}!important",
                    f"--focus-ring:{info}!important",
                    f"--success-soft:{_soft(success)}!important",
                    f"--warning-soft:{_soft(warning)}!important",
                    f"--danger-soft:{_soft(danger)}!important",
                    f"--info-soft:{_soft(info)}!important",
                    f"--reasoning-soft:{_soft(reasoning)}!important"):
                assert decl in block, (mode, ground, decl)


def test_post_signin_css_deferred_banner_and_pair_stay_eager():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".devices-section .lan-url-list{",
                     ".devices-pair-form{", ".pair-card{",
                     ".qr-wrap{", ".pair-code{", ".device-row{",
                     ".devices-unreachable{", ".threat-list{",
                     ".cert-fingerprint{", ".fit-row{",
                     ".diagrams-section .diagrams-picker{",
                     ".image-ops{", ".writing-studio{",
                     ".writing-panel{", ".polish-suggestion{",
                     ".privacy-overview-grid{", ".builder-steps{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    # Global LAN banner and the pre-auth /pair page stay eager.
    assert ".lan-banner{" in style or ".lan-banner {" in style
    assert "#sangam-lan-http-banner" in style
    assert ".pair-card-page{" in style


def _first_load_gz() -> int:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    return sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
               for p in files)


def test_first_load_reclaimed_and_pins_truthful():
    total = _first_load_gz()
    assert total < 423_234, total  # RAM seam pin; lane reclaims
    assert total <= 455_000  # budget unchanged, never raised
    headroom = 455_000 - total
    agents = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert f"{total:,} B gz" in agents, total
    assert f"{headroom:,} B headroom" in agents, headroom
    stale = []
    for path in sorted((_ROOT / "tests").glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"== (42\d_\d+)", text):
            if int(match.group(1).replace("_", "")) != total:
                stale.append((path.name, match.group(1)))
    assert stale == [], stale
