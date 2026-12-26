"""Lane H5: settings/design/accessibility/plain-error regressions.

Measured in real Chromium against the real backend (desktop 1280 +
phone 390, fresh account):

- A white/yellow custom accent warned "the accent colour as text
  (links, selected states) … 1.17:1" while links on screen use the
  ink-mixed --accent-text at ~6:1 — a false warning. The raw accent
  does show as marks (selected outlines, progress), which went
  unnamed. And the first custom colour showed no warning at all:
  it applies through a lazy module after the synchronous check.
- Saving a provider key with no secret-keeping key returned an
  authored plain 503 ("…not set up yet… Restart… Nothing was
  saved.") that the frontend replaced with "not ready yet, try
  again in a moment" — retrying could never work. A failed save
  also put a check mark on the Save button, erasing its word.
- Settings search listed prefix lookalikes beside the exact place:
  'mic' -> Microsoft 365, 'lan' -> Language.
- Reset design kept the colour-vision choice (by design) while its
  dialog implied motion/comfort choices all reset.

Verified good at base (no change): theme/accent/colour-vision apply
whole-app and persist across reload; search landings focus their
control desktop+390px; keyboard Tab order with visible outline,
ArrowDown/Enter/Escape in search; delete-account disabled reason,
wrong-password plain error + focus; profile trim + persistence;
44px phone targets, no horizontal overflow.
"""
from __future__ import annotations

import gzip
import json
import re
import subprocess
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def _node(script: str):
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def test_contrast_warning_measures_the_link_colour_on_screen():
    url = (_FE / "js/shared/saved_themes.js").as_uri()
    data = _node(f"""
import {{ checkThemeContrastPairs }} from {json.dumps(url)};
const paper = {{ textPrimary: '#262019', bgBase: '#F3EDE0' }};
const white = checkThemeContrastPairs({{ accent: '#FFFFFF', onAccent: '#000000', ...paper }});
const yellow = checkThemeContrastPairs({{ accent: '#FFFF00', onAccent: '#000000', ...paper }});
const marigold = checkThemeContrastPairs({{ accent: '#8A4B12', onAccent: '#FFF9F0', ...paper }});
console.log(JSON.stringify({{ white, yellow, marigold }}));
""")
    for name in ("white", "yellow"):
        pairs = {p["pair"]: p for p in data[name]}
        # Links (ink-mixed) stay readable; raw accent marks do not.
        assert pairs["accent-text"]["passes"] is True, (name, pairs)
        assert pairs["accent-text"]["ratio"] > 4.5
        assert pairs["accent-mark"]["passes"] is False, (name, pairs)
        assert pairs["accent-mark"]["ratio"] < 1.2
    pairs = {p["pair"]: p for p in data["marigold"]}
    assert pairs["accent-text"]["passes"] is True
    assert pairs["accent-mark"]["passes"] is True
    studio = _read("js/features/settings/theme_tokens.js")
    assert "links and selected words on the page background" in studio
    assert "accent marks (selected outlines and progress)" in studio
    # First custom colour applies via a lazy module: re-check after.
    assert studio.count("setTimeout(updateWarnings, 350)") == 1  # RL seam: lazy first-apply only


def test_authored_plain_503_reaches_the_person_raw_never_does():
    url = (_FE / "js/shared/http.js").as_uri()
    data = _node(f"""
import {{ plainApiMessage }} from {json.dumps(url)};
console.log(JSON.stringify([
  plainApiMessage(503, "Sangam's secret-keeping key is not set up yet, so this cannot be saved safely. Restart Sangam from its normal launcher, then try again. Nothing was saved."),
  plainApiMessage(503, "Connection refused: errno 111 at /srv/app/main.py"),
  plainApiMessage(500, "Something authored and plain sounding here. Try again later please."),
  plainApiMessage(502, "The model did not answer, so no suggestion was made. Try again in a moment."),
  plainApiMessage(503, "raw detail"),
]));
""")
    assert "secret-keeping key is not set up" in data[0]
    assert "errno" not in data[1] and "main.py" not in data[1]
    assert "authored" not in data[2]  # 500 stays generic
    assert "model did not answer" in data[3]
    assert data[4] != "raw detail"


def test_failed_key_save_restores_its_word_not_a_check_mark():
    sections = _read("js/features/settings/sections.js")
    assert "fa-solid fa-check" not in sections.split("Could not save key")[1].split("finally")[0]
    assert "btn.textContent = btn.getAttribute('aria-label')" in sections


def test_search_drops_prefix_lookalikes_when_exact_place_exists():
    page = _read("js/features/settings/settings_page.js")
    assert "const lookalike = (label, terms, desc) => qwords.length === 1" in page
    assert "if (exactExists) ranked = ranked.filter((r) => !r.look);" in page
    # Connected services (async) obey the same rule: mic != Microsoft.
    assert "!(exactExists && lookalike(label," in page
    assert "announce(ranked.length" in page


def test_reset_design_dialog_says_colour_vision_is_kept():
    studio = _read("js/features/settings/theme_tokens.js")
    assert "Your colour-vision choice, saved themes and chats are kept." in studio


def test_first_load_budget():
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
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz
