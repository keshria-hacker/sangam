"""P51B16-C: custom-background focus guard, modal/palette fold fit.

Measured before (probe_p51b16_c_ui): a custom --bg-base alone
(preset accent, no custom --accent) left the stylesheet focus ring
at 2.32:1 (light theme on black), 1.75:1 (dark on white) and
1.52:1 (dark on yellow) — the B15 derivation only ran when a
custom accent was present. The background and text colours are
explicit picks, AA-warned in Theme Studio; the focus ring is
derived and never picked, so it is now guarded on this path too.
After: 3.72 / 3.75 / 3.59. Explicit --focus-ring still wins.
"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKENS = (ROOT / "mainfiles/frontend/js/shared/theme_tokens.js").read_text(
    encoding="utf-8")
TOKENS_URL = (ROOT / "mainfiles/frontend/js/shared/theme_tokens.js").as_uri()


def test_custom_bg_alone_derives_guarded_focus_ring():
    block = TOKENS[TOKENS.index("P51B16-C:"):]
    # Guard lives in the no-custom-accent branch and reads the
    # effective (preset) accent from computed style.
    assert "map['--bg-base']" in block
    assert "getComputedStyle(root).getPropertyValue('--accent')" in block
    assert "deriveFocusRing(" in block
    # Explicit focus ring still wins; translucent bg does not derive.
    assert "hasOwnProperty.call(map, '--focus-ring')" in block
    assert "bg[3] >= 1" in block
    # clearThemeTokens removes it via the token table.
    assert "{ name: '--focus-ring', kind: 'color' }" in TOKENS


def test_derived_ring_clears_floor_on_extreme_grounds():
    script = (
        "import { deriveFocusRing, contrastRatio, parseColorToRgb }"
        f" from {json.dumps(TOKENS_URL)};\n"
        """
        const cases = [
          // preset accents on the measured extreme grounds
          ['#8A4B12', '#000000'], ['#DFA66B', '#FFFFFF'],
          ['#DFA66B', '#FFEB00'], ['#255C9E', '#000000'],
          ['#8EC0FF', '#FFFFFF'], ['#006B62', '#FFEB00'],
        ];
        const out = cases.map(([a, bg]) => {
          const ring = deriveFocusRing(
            parseColorToRgb(a).slice(0, 3),
            parseColorToRgb(bg).slice(0, 3));
          return contrastRatio(parseColorToRgb(ring).slice(0, 3),
                               parseColorToRgb(bg).slice(0, 3));
        });
        console.log(JSON.stringify(out));
        """)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True, check=True)
    ratios = json.loads(result.stdout)
    assert len(ratios) == 6
    assert all(r >= 3.5 for r in ratios), ratios
