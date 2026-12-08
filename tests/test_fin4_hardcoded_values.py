"""Tests for Phase 2D batch FIN-4 (hardcoded-value pass, D-FIN-4-1...D-FIN-4-9).

Pins the per-literal outcome of the FIN-4 audit of
``mainfiles/frontend/css/style.css``: 11 hex lines outside the token
definitions, 9 waived with a recorded reason each, 2 tokenised to
``var(--text-primary)``; the 95 ``rgb()/rgba()`` occurrences with the 8
numeric scrims outside token blocks; and the SLOP-07 card-radius split
(``--radius-10`` 14 sites / ``--radius-12`` 11 sites, KEEP per D-STAB10-3).

Non-vacuity: on the stashed pre-FIN-4 baseline the two tokenisation
assertions fail (the baseline has ``color:#fff`` on ``.file-chip-icon``
and ``stroke:#fff`` on ``.kn-node.selected``) and the hex total is 119
instead of 117. The pin tests are proven by mutation (see the batch
record in docs/planning/RESUME.md): changing a waived literal or a
scrim value fails the pin, then reverted.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "mainfiles/frontend/css/style.css"
CONSTANTS_JS = ROOT / "mainfiles/frontend/js/shared/constants.js"
KNOWLEDGE_JS = ROOT / "mainfiles/frontend/js/features/knowledge/knowledge.js"

# Token-definition blocks (line ranges, 1-based, inclusive): :root,
# light, dark, high-contrast, accent/font overrides. Everything else is
# a usage site.
TOKEN_RANGES = [(15, 110), (112, 181), (182, 278), (1489, 1495), (1613, 1630)]

HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
RGBA_RE = re.compile(r"rgba?\([^)]*\)")


def _lines():
    return CSS.read_text().splitlines()


def _in_token_block(lineno):
    return any(a <= lineno <= b for a, b in TOKEN_RANGES)


def _luminance(hex_color):
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))

    def _lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = _lin(r), _lin(g), _lin(b)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# --- FIN-4 per-literal table -------------------------------------------------
# Waived (D-FIN-4-1...D-FIN-4-5): (line, literal) that must stay exactly so.
WAIVED_HEX = [
    (556, "#fff"),    # D-FIN-4-4 gallery overlay glyph
    (1530, "#fff"),   # D-FIN-4-1 diagram canvas
    (1530, "#222"),   # D-FIN-4-1 diagram text
    (1538, "#222"),   # D-FIN-4-1 diagram text
    (1539, "#e7edf5"),  # D-FIN-4-1 diagram node fill
    (1539, "#556781"),  # D-FIN-4-1 diagram strokes
    (1540, "#556781"),  # D-FIN-4-1 diagram edge strokes
    (1541, "#556781"),  # D-FIN-4-1 diagram marker fill
    (3553, "#fff"),   # D-FIN-4-2 HTML preview frame
    (3554, "#fff"),   # D-FIN-4-2 React preview frame
    (3822, "#fff"),   # D-FIN-4-3 QR quiet zone
]


def test_waived_hex_literals_stay_put():
    lines = _lines()
    for lineno, literal in WAIVED_HEX:
        line = lines[lineno - 1]
        assert literal in line, f"line {lineno}: {literal!r} missing from {line!r}"
        assert not _in_token_block(lineno), f"line {lineno} moved into a token block?"


def test_tokenised_sites_use_text_primary():
    text = CSS.read_text()
    # D-FIN-4-6: file-chip glyph on FILE_ICON_MAP data colours.
    m = re.search(r"\.file-chip-icon\{[^}]*\}", text)
    assert m and "color:var(--text-primary)" in m.group(0), m.group(0) if m else "no .file-chip-icon rule"
    assert "#fff" not in m.group(0)
    # D-FIN-4-7: knowledge-graph selected stroke (white was 1.04:1 on the
    # light canvas; --text-primary is 16.09:1 there).
    m = re.search(r"\.kn-node\.selected\{[^}]*\}", text)
    assert m and "stroke:var(--text-primary)" in m.group(0), m.group(0) if m else "no .kn-node.selected rule"
    assert "#fff" not in m.group(0)


def test_hex_total_is_117_after_tokenisation():
    # 119 at base (plan §1.3, re-measured) minus the 2 tokenised literals.
    total = sum(len(HEX_RE.findall(line)) for line in _lines())
    assert total == 117, f"{total} hex literals (expected 117)"


def test_no_hex_outside_token_blocks_except_waived():
    lines = _lines()
    waived_lines = {lineno for lineno, _ in WAIVED_HEX}
    for i, line in enumerate(lines, start=1):
        if _in_token_block(i) or i in waived_lines:
            continue
        assert not HEX_RE.search(line), f"line {i}: unrecorded hex literal: {line!r}"


# --- rgb()/rgba() audit -------------------------------------------------------
# Numeric scrims outside token blocks (D-FIN-4-4/D-FIN-4-5): a scrim must
# darken in both themes, so no theme token applies. (line, literal)
WAIVED_SCRIMS = [
    (552, "rgba(0,0,0,.6)"),    # gallery gradient
    (556, "rgba(0,0,0,.5)"),    # gallery icon button
    (873, "rgba(10,10,12,.6)"),  # sidebar scrim
    (987, "rgba(0,0,0,.55)"),   # chat-compare dialog backdrop
    (2314, "rgba(0,0,0,.55)"),  # file-preview dialog backdrop
    (2492, "rgba(10,10,12,.6)"),  # modal overlay
    (2624, "rgba(10,10,12,.6)"),  # confirm overlay
    (2634, "rgba(10,10,12,.6)"),  # devices-confirm dialog backdrop
]


def test_rgb_total_is_95():
    total = sum(len(RGBA_RE.findall(line)) for line in _lines())
    assert total == 95, f"{total} rgb()/rgba() occurrences (expected 95)"


def test_numeric_rgba_outside_token_blocks_is_only_the_waived_scrims():
    lines = _lines()
    found = []
    for i, line in enumerate(lines, start=1):
        if _in_token_block(i):
            continue
        for lit in RGBA_RE.findall(line):
            if lit.startswith("rgba(var(") or lit.startswith("rgb(var("):
                continue  # token-derived (accent/danger rgb triplets)
            found.append((i, lit))
    assert found == WAIVED_SCRIMS, f"numeric rgba outside token blocks changed: {found}"


# --- contrast evidence for the two tokenisations ------------------------------
def _file_icon_colours():
    text = CONSTANTS_JS.read_text()
    # 21 map entries, 12 distinct data colours.
    return sorted(set(re.findall(r"color:\s*'(#[0-9A-Fa-f]{6})'", text)))


def _light_text_primary():
    lines = _lines()
    for i in range(112, 182):  # light theme block
        m = re.search(r"--text-primary:(#[0-9A-Fa-f]{6})", lines[i - 1])
        if m:
            return m.group(1)
    raise AssertionError("light --text-primary not found")


def _kn_type_colours():
    text = KNOWLEDGE_JS.read_text()
    m = re.search(r"const TYPE_COLORS = \{(.*?)\};", text, re.S)
    assert m, "TYPE_COLORS not found"
    return re.findall(r"'(#[0-9A-Fa-f]{6})'", m.group(1)) + ["#888888"]


def test_file_chip_glyph_contrast_in_light_mode():
    # D-FIN-4-6: --text-primary (#201D17) passes WCAG 3:1 non-text on all
    # 12 FILE_ICON_MAP chip colours; the old #fff failed on 5 of 12.
    dark = _light_text_primary()
    colours = _file_icon_colours()
    assert len(colours) == 12, f"{len(colours)} chip colours"
    worst = min((_contrast(c, dark), c) for c in colours)
    assert worst[0] >= 3.0, f"worst chip {worst[1]}: {worst[0]:.2f}:1"
    old_worst = min((_contrast(c, "#FFFFFF"), c) for c in colours)
    assert old_worst[0] < 3.0, "old white glyph unexpectedly passes everywhere"


def test_graph_selected_ring_contrast_in_light_mode():
    # D-FIN-4-7: --text-primary (#201D17) vs the light canvas #FBFAF6 and
    # every TYPE_COLORS fill; the old #fff was 1.04:1 on the canvas.
    dark = _light_text_primary()
    assert _contrast("#FBFAF6", dark) >= 10.0, "ring invisible on light canvas"
    assert _contrast("#FBFAF6", "#FFFFFF") < 1.1, "baseline changed?"
    for fill in _kn_type_colours():
        assert _contrast(fill, dark) >= 3.0, f"fill {fill}: {_contrast(fill, dark):.2f}:1"


# --- SLOP-07 distribution pin --------------------------------------------------
def test_card_radius_split_distribution_is_pinned():
    # D-FIN-4-8 (KEEP, D-STAB10-3): --radius-10 at 14 usage sites,
    # --radius-12 at 11. A unification must update this pin deliberately.
    text = CSS.read_text()
    assert text.count("var(--radius-10)") == 14
    assert text.count("var(--radius-12)") == 11
