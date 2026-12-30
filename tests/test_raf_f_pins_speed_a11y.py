"""Round AF lane F — stale pins, first-load, tablet coarse 44px.

Reproduced at seam a43406155:
- Tool registry is really 105 (94 + RAA-F computer x11; delegate /
  surface / schema pins already say 105 and every surface agrees),
  but seven older pins still said 94 and failed.
- Tables are really 192 (188 + RAA-F computer x3 + RZ-A
  folder_grants); the cold-start pin still said 188.
- Design-token literals: auth password padding 76px and the
  computer-control Stop row rem literals.
- Chromium coarse-pointer at 700/768/1024px (tablet widths the
  phone rules never reach): token counter 28px, composer textarea
  36px, sidebar filter 32px wide, composer-more pills 38px — later
  min-width:641px desktop rules silently overrode the coarse 44px
  floors (same bug class as P51B98-C). Phone 390px was already 44.
- Contrast measured, not assumed: semantic badge text on its soft
  tint over base/surface/elevated grounds is >=4.5:1 in both
  themes; that pass is pinned below so it cannot drift silently.
- Speed: the workflow step-palette CSS block (only the deferred
  workflows surface uses it) leaves eager style.css for the
  already-deferred surfaces.css, paying for the a11y re-floor.
"""
from __future__ import annotations

import gzip
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_tool_count_pin_is_the_real_105_everywhere():
    from backend.capability_manifest import TOOL_SURFACE
    from backend.capability_orchestration import BUILTIN_TOOL_NAMES
    from backend.permission_policy import PERMISSION_MATRIX
    from backend.tools import builtin  # noqa: F401 — registers tools
    from backend.tools.registry import registry
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS

    names = set(registry.list_all())
    assert len(names) == 105  # 94 + RAA-F computer x11
    computer = {n for n in names if n.startswith("computer_")}
    assert len(computer) == 11, computer
    # Every surface agrees — the count is real, not a stray register.
    assert frozenset(names) == BUILTIN_TOOL_NAMES
    assert set(PERMISSION_MATRIX) == names
    assert set(TOOL_RESULT_SCHEMAS) == names
    assert set(TOOL_SURFACE) == names
    # No stale 94 pin survives anywhere in the suite.
    stale = []
    for path in sorted((_ROOT / "tests").glob("test_*.py")):
        if path.name != Path(__file__).name and "len(names) == 9" + "4" in path.read_text(encoding="utf-8"):
            stale.append(path.name)
    assert stale == [], stale


def test_table_pin_is_the_real_192():
    cold = (_ROOT / "tests" / "test_round_t_d_coldstart.py").read_text(
        encoding="utf-8")
    assert "b6510a5252a17dc3 192" in cold
    assert "188" not in cold.split("assert lines[3]")[1].splitlines()[0]


def test_design_token_literals_gone():
    style = _read("css/style.css")
    assert "padding-right:76px" not in style
    assert "--password-clearance:max(calc(var(--space-24) + var(--space-14)),72px)" in style
    cc = _read("js/features/settings/computer_control.js")
    assert "gap:0.5rem" not in cc and "0.6rem" not in cc
    assert "gap:var(--space-4)" in cc


def test_tablet_coarse_44px_refloor_wins_cascade():
    style = _read("css/style.css")
    # The re-floor must come after the min-width:641px shrink rules
    # that beat the earlier coarse floors at tablet widths.
    refloor = style.rindex("RAF-F")
    assert refloor > style.rindex(".composer-meta .token-counter{height:28px")
    block = style[refloor:]
    assert "@media (pointer:coarse)" in block
    for selector in (".composer-meta .token-counter",
                     ".composer-textarea",
                     ".sidebar-search-filter",
                     ".composer-more .pill-control",
                     ".composer-more .query-mode-toggle",
                     ".tab{"):
        assert selector in block, selector
    assert block.count("44px") >= 5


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


def test_semantic_badge_contrast_at_least_aa_on_card_grounds():
    # (soft tint rgb, alpha, text) as shipped in style.css tokens;
    # badge rules pair color:var(--x) with background:var(--x-soft).
    data = {
        "light": (["#F3EDE0", "#F8F3E8", "#FCF9F1"], {
            "danger": ((178, 51, 51), 0.11, "#A02C2C"),
            "warning": ((150, 95, 25), 0.14, "#7F4F12"),
            "success": ((28, 117, 42), 0.13, "#176324"),
            "info": ((45, 106, 171), 0.13, "#235A90"),
            "reasoning": ((119, 82, 206), 0.12, "#6240B0")}),
        "dark": (["#1C1A17", "#23201B", "#2A2620"], {
            "danger": ((240, 127, 127), 0.13, "#F07F7F"),
            "warning": ((226, 161, 62), 0.15, "#E2A13E"),
            "success": ((84, 192, 126), 0.14, "#54C07E"),
            "info": ((110, 168, 230), 0.15, "#6EA8E6"),
            "reasoning": ((167, 139, 250), 0.14, "#B094FC")}),
    }
    style = _read("css/style.css")
    for theme, (grounds, badges) in data.items():
        for name, (rgb, alpha, fg) in badges.items():
            assert fg in style, (theme, name, fg)  # pin the shipped token
            for ground in grounds:
                bg = tuple(round(a * alpha + b * (1 - alpha))
                           for a, b in zip(rgb, _hex(ground), strict=True))
                assert _ratio(_hex(fg), bg) >= 4.5, (theme, name, ground)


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


def test_first_load_reclaimed_and_wf_palette_deferred():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    # Workflow step palette: deferred surface only, out of first load.
    assert ".wf-palette {" not in style
    assert ".wf-palette {" in surfaces
    assert ".wf-palette-search { width: 100%; min-height: 44px; }" in surfaces
    total = _first_load_gz()
    assert total < 428_701, total  # seam pin; lane must not regress it
    assert 455_000 - total >= 26_299, total
