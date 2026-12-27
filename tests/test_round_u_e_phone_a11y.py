"""Round U lane E — phone touch target + colour-vision toast cues.

Reproduced in real Chromium (390px/320px coarse touch + desktop
1280, isolated backend, mock provider) on base ed96dfc5b:

- Settings -> Models & providers: every standalone "Get a <provider>
  key" link measured 19px tall (97x19 etc.) — a text line, not a
  touch target, beside 44px Save buttons. It now carries
  .provider-key-link: 40px desktop control law, 44px coarse.
  Verified after the fix: 97x44 at 390px and 320px, 97x40 desktop.
- Colour-vision mode (deuteranopia on, via Settings -> Appearance):
  success/error/info toasts got their non-colour edge cues
  (solid/double/dotted) but warning kept the 1px default border —
  the dashed cue the palette comment promises was never emitted.
  Info toast icon/progress also used the accent, so the palette's
  info colour never reached them. Verified after the fix:
  warning 4px dashed in the palette colour, info icon/progress
  follow --info.

Audited clean in the same runs (no change made): chat, drawer,
tab picker, Work/Create/Knowledge/Library subsections and all
Settings categories at 390px — no document horizontal overflow,
no sub-44px phone targets besides the key links (checkboxes sit
in 44px label rows), no unnamed visible controls once
content-visibility-skipped cards are excluded (Extensions hint
"overflow" was pre-render geometry of skipped cards; scrolling
them into view measured clean); Back closes notifications and
the model picker only with the chat draft kept and focus returned,
drawer -> profile -> Back closes profile only (focus back on the
profile button), next Back closes the drawer; text contrast
passes WCAG AA in light/dark/OLED on chat and Models; reduced
motion leaves no running animations and scroll-behavior auto.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_get_a_key_link_is_a_real_touch_target():
    src = _read("js/features/settings/sections.js")
    assert 'class="settings-hint provider-key-link"' in src
    css = _read("css/surfaces.css")
    assert ".provider-key-link{display:inline-flex; align-items:center; min-height:40px;" in css
    assert "@media (pointer:coarse){.provider-key-link{min-height:44px;}}" in css


def test_colour_vision_toast_edges_cover_warning_and_info():
    src = _read("js/shared/theme_tokens.js")
    seg = src[src.index("function _paletteCss(mode) {"):]
    seg = seg[:seg.index("export function applyColourVision")]
    # All four status edges: solid / dashed / double / dotted.
    for rule in (".toast.success{border-left:4px solid var(--success);}",
                 ".toast.warning{border-left:4px dashed var(--warning);}",
                 ".toast.error{border-left:6px double var(--danger);}",
                 ".toast.info{border-left:4px dotted var(--info);}"):
        assert rule in seg, rule
    # Info icon/progress follow the palette, not the accent.
    assert ".toast.info .toast-icon{color:var(--info);background:var(--info-soft);}" in seg
    assert ".toast.info .toast-progress{background:var(--info);}" in seg


def test_first_load_within_budget():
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
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    assert total <= 455_000, total
