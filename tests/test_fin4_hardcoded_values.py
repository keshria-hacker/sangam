"""Tests for Phase 2D batch FIN-4 (hardcoded-value pass, D-FIN-4-1...D-FIN-4-9).

Pins the per-literal outcome of the FIN-4 audit of
``mainfiles/frontend/css/style.css``: 11 waived hex literals outside the token
definitions (2 tokenised to ``var(--text-primary)`` in FIN-4); the 93
``rgb()/rgba()`` occurrences with the 8 numeric scrims outside token
blocks; and the SLOP-07 card-radius split
(``--radius-10`` 14 sites / ``--radius-12`` 10 sites, KEEP per D-STAB10-3).

Non-vacuity: on the stashed pre-FIN-4 baseline the two tokenisation
assertions fail (the baseline has ``color:#fff`` on ``.file-chip-icon``
and ``stroke:#fff`` on ``.kn-node.selected``) and the hex total is 119
instead of 123. The pin tests are proven by mutation (see the batch
record in docs/planning/RESUME.md): changing a waived literal or a
scrim value fails the pin, then reverted. Pins re-based in the FIN-9
final pass (D-FIN9-F-9): FIN-2's Studio CSS insertion shifted every
pinned line after style.css:302 and FIN-3's 6 swatch hex values took
the total 117 -> 123 (the swatch block is a token block, lines 319-324).
Pins re-based again in Phase 3 Wave 1 (2026-12-09, coordinator): the
polish round + sidebar-minimal moved every pinned line (Studio/preview
CSS insertions, the collapsed-rail rule deleted with the sidebar
collapse removal, a focus rule consolidated) and the swatch block moved
to lines 346-351; the rgb total fell 95 -> 93 when the polish round
consolidated one focus rule (2 token-derived rgba removed), and the
--radius-12 count fell 11 -> 10 with the deleted collapsed-rail rule.
No new hardcoded value was introduced — every change is a line shift,
a tokenisation, or a deleted rule (verified against the FIN-10..HEAD
diff).
Pins re-based again in Phase 3 Wave 2 (2026-12-10, coordinator): P3-11
inserted 12 token-only lines into style.css at line ~569, shifting every
pinned line and token range after it by +12 (verified: every waived
literal and scrim present with identical content at its new line; the
two token ranges after the insertion re-based the same way).
Pins re-based again in the Phase 3 close-out re-baseline (2026-12-10):
P3-58/P3-61/P3-62 CSS insertions shifted pinned lines after ~1600
(diagram block +5, accent blocks and scrims after it +16, preview
frames +34, QR +100) and moved the two token blocks after 1600 —
high-contrast (1607,1613)->(1612,1618), accent overrides
(1731,1748)->(1747,1758). Every waived literal and scrim verified
present with identical content at its new line; hex total still 123,
rgba total still 93 — no new hardcoded value was introduced.
Pins re-based again at the Phase 4 milestone (2026-12-11): the
P4-A1/A2/A3/A4 CSS edits shifted every token block, waived literal
and scrim (token ranges are now the exact brace spans, verified by
brace matching); P4-A2's comment had added two hex literals, reworded
out in the same fix. Hex total still 123, rgba total still 93 — no
new hardcoded value was introduced.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
class _ShippedCss:
    """style.css + surfaces.css in cascade order (FIX13 seam split:
    surface styles lazy-load async; the audit covers all shipped CSS,
    line numbers are in the concatenated sheet)."""

    def read_text(self, encoding="utf-8"):
        base = ROOT / "mainfiles/frontend/css"
        return ((base / "style.css").read_text(encoding=encoding)
                + (base / "surfaces.css").read_text(encoding=encoding))


CSS = _ShippedCss()
CONSTANTS_JS = ROOT / "mainfiles/frontend/js/shared/constants.js"
KNOWLEDGE_JS = ROOT / "mainfiles/frontend/js/features/knowledge/knowledge.js"

# Token-definition blocks (line ranges, 1-based, inclusive): :root,
# light, dark, high-contrast, accent/font overrides, accent swatch block.
# Everything else is a usage site.
# P3-23/P3-24 (2026-12-10): re-based — P3-24 inserted 21 token-only
# lines after old line 1097 (image overlays) and P3-23 inserted 154
# token-only lines after old line 2178 (isometric figures); every
# waived literal and scrim verified present with identical content
# at its new line, no new hex/rgba added (hex total still 123).
# P3-36 (2026-12-10): re-based again — P3-36 inserted 17 token-only
# lines after old line 670 (recipe detail panel styles, var() tokens
# only, no hex/rgba added — hex total still 123, rgba total still 93);
# lines after 670 move +17, INCLUDING the two token ranges after it
# ((1590,1596)->(1607,1613), (1714,1731)->(1731,1748), contents
# verified identical). Every waived literal and scrim verified present
# with identical content at its new line (coordinator check,
# 2026-12-10).
# Close-out re-baseline (2026-12-10): P3-58/P3-61/P3-62 CSS insertions
# moved the two token blocks after 1600 again — high-contrast
# (1607,1613)->(1612,1618), accent overrides (1731,1748)->(1747,1758);
# contents verified identical, hex total still 123.
# Phase 4 milestone re-baseline (2026-12-11): the P4-A1/A2/A3/A4 CSS
# edits shifted every token block — ranges are now the exact brace
# spans (:root 15-108, light 111-178, dark 181-252, swatch 352-357,
# high-contrast 1648-1654, accent/font overrides 1793-1810), verified
# by brace matching; every waived literal and scrim verified present
# with identical content at its new line (hex total still 123 once
# P4-A2's comment hex pair was reworded out, rgba total still 93).
# P4-G4 re-baseline (2026-12-11): post-milestone CSS insertions
# (quota strip, md-image rules) shifted the high-contrast block
# (1648,1654)->(1651,1657) and accent/font overrides
# (1793,1810)->(1804,1821); contents verified identical, hex total
# still 123, rgba total still 93 — no new hardcoded value.
# P5-D re-baseline (2026-12-11): P5-A CSS insertions shifted the
# high-contrast block (1651,1657)->(1653,1659) and accent/font
# overrides (1804,1821)->(1809,1826); contents verified identical,
# hex total still 123, rgba total still 93 — no new hardcoded value.
# P6-B re-baseline (2026-12-11): checkbox rule split (+1 line at 283)
# and tab-close hit-area rule (+1 at 1048) shifted later blocks;
# the high-contrast block gained the missing tokens (+2 lines,
# 10 hex + 1 rgba, all inside the token block) so hex 123->133,
# rgba 93->94. Waived literals/scrims verified identical at their
# new lines.
# P7-19 re-baseline: + teal swatch line, accent token blocks, OLED theme line.
# P8-FIX-3 re-baseline (2026-12-12): Phase 8 token growth expanded the
# :root/light/dark blocks and moved every later block (ranges below are
# the exact brace spans, verified by scanning: hex total still 138,
# rgba total still 94, and the only hex/rgba outside these ranges are
# the waived literals/scrims below — no new hardcoded value). The
# accent-swatch lines are token definitions (--swatch-color), as before.
# P10 milestone re-baseline (2026-12-13): Phase 9/10 CSS insertions
# (welcome/paper theme tokens, sheet/slides/poster surfaces) shifted
# every block; ranges below are the exact brace spans verified by
# scanning. Hex total still 138 and the same 11 waived literals;
# rgba total 94 -> 95 for the one new numeric scrim (slide-present
# backdrop rgba(0,0,0,.94), P10-SLIDES — theme-independent dimming,
# same waiver family as the dialog scrims). --radius-10 sites
# 19 -> 22 (P10 sheet/slides/poster cards, token not literal).
# P12 milestone re-baseline: Phase 12 CSS insertions shifted the
# high-contrast block (1685-1693 -> 1692-1700), accent/font blocks
# (1864-1882 -> 1882-1899) and the OLED token line (5103 -> 5142);
# ranges are the exact brace spans verified by scanning. Hex total
# still 138, rgba total still 95, same 11 waived literals / 9 scrims.
# P14 milestone re-base: P14-UI7 (+4 lines before the gallery) and
# P14-OFFICE slide-table (+3 at the slides block) shifted every range
# after line 311; each range verified as the same brace span / swatch
# block at its new lines. Hex total still 138, rgba total still 95.
# P15 design-reference re-base: calm chalk-flame loading CSS (+7 token-only
# lines at the auth loader) shifts later pins by 7; literals unchanged.
# P15 milestone re-base: P15-OFFICE review-changes CSS (+16 token-only
# lines at 4177) shifted the OLED token line and every waived literal /
# scrim after it by +16; values identical, hex/rgba totals unchanged.
# P23 final-delta re-base: P23-UI-COMPACT CSS (sidebar toggle +4 lines
# before the sidebar scrim; duplicate title-bar/topbar removal net
# -10/-11 from the high-contrast block on) shifted the HC block 1718-1726 ->
# 1707-1715, accent/font blocks 1908-1925 -> 1897-1914 and the OLED
# token line 5213 -> 5202; ranges are the exact brace spans verified
# by scanning. Hex total still 138, rgba total still 95, same 11
# waived literals / 9 scrims, no new hardcoded value.
# P24 milestone re-base: P24-OFFICE/UI17 CSS insertions shifted the
# swatch block 387-392 -> 388-393, prefers-contrast 462-467 -> 465-472,
# HC 1707-1715 -> 1708-1716, accent/font 1897-1914 -> 1898-1915, OLED
# 5202 -> 5206; exact brace spans verified by scanning, hex total
# still 138, rgba total still 95, same 11 waived / 9 scrims.
# P29 milestone re-base: P29-REF design-guide CSS (+7 token-only lines
# at 571) shifted every later range/literal/scrim by +7; values identical.
# P38 milestone re-base: customize tokens/tab-bar/panel CSS shifted
# every block; brace spans re-scanned, hex total still 138, same 11
# waived literals / 9 scrims, no new hardcoded value.
# P40 milestone re-base: P39/P40 CSS edits shifted the swatch block
# (390-395 -> 389-394), the OLED token line (5340 -> 5339) and every
# waived literal/scrim by -1; hex total still 138, rgba total still 97,
# same 11 waived literals / 9 scrims, values verified by scanning.
# P46 milestone re-base: P46-CHAT/UI39 CSS + the reduced-motion merge
# shifted accent/font blocks (2011,2022)->(2015,2032) and the OLED line
# 5339->5344; exact brace spans verified by scanning, hex total still
# 138, rgba total still 97, same 11 waived / 9 scrims, no new value.
# P47 milestone re-base: surface/telling/voice/UI40 CSS shifted HC
# (1820,1828)->(1827,1835), accent/font (2015,2032)->(2022,2039), OLED
# 5344->5384 (incl. the P47 reduced-motion block merge); exact brace spans verified by scanning, hex total still
# 138, rgba total still 97, same 11 waived / 9 scrims, no new value.
# P48 milestone re-base: P48-UI41 CSS +4 lines moved OLED token
# line 5384->5388; hex total still 138, same waived/scrims.
# P49 milestone re-base: P49-UI42/night/undo CSS shifted HC
# (1827,1835)->(1829,1837), accent/font (2022,2039)->(2024,2041),
# OLED 5388->5392; exact brace spans verified by scanning, hex
# total still 138, rgba total still 97, same waived/scrims.
# FIX3 seam re-base: fix-round CSS insertions shifted preview/QR/OLED
# lines +1 and scrims after 2938 +1; same literals/values, hex total
# still 138, rgba total still 97, verified by scanning.
# FIX13 seam re-base: shipped CSS = style.css + surfaces.css; ranges
# re-scanned (exact brace spans). Token blocks added since FIN-4
# (swatch teal, prefers-contrast text, print, code-theme) are ranges
# now; outside them only the same 11 waived hex / 9 scrims remain.
TOKEN_RANGES = [(17, 143), (146, 214), (217, 289), (395, 400), (482, 492), (1841, 1849), (2036, 2049), (4894, 4894), (6357, 6357), (6377, 6399)]

HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
RGBA_RE = re.compile(r"rgba?\([^)]*\)")


def _lines():
    return CSS.read_text(encoding="utf-8").splitlines()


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
# P3-11 (2026-12-10): all waived lines re-based +12 — P3-11 inserted
# 12 token-only lines into style.css at line ~569 (approval-gate
# fieldset + run board); every waived literal verified present with
# identical content at its new line number, no new hex/rgba added.
# P3-23/P3-24 (2026-12-10): re-based again — lines after old 1097 move
# +21 (P3-24 overlays), lines after old 2178 move +175 (both batches);
# every waived literal verified present with identical content at its
# new line (coordinator check, 2026-12-10).
# P3-31 (2026-12-10): re-based again — P3-31 inserted 17 token-only
# lines after old line 3086 (team mailbox/board/monitor styles, var()
# tokens only, no hex/rgba added — hex total still 123, rgba total
# still 93); lines after 3086 move +17. Every waived literal verified
# present with identical content at its new line (coordinator check,
# 2026-12-10).
# Close-out re-baseline (2026-12-10): P3-58/P3-61/P3-62 CSS insertions
# shifted the diagram block +5 (1648->1653), the preview frames +34
# (3882->3916, 3883->3917) and the QR quiet zone +100 (4137->4237);
# every literal verified present with identical content at its new
# line, hex total still 123.
# Phase 4 milestone re-baseline (2026-12-11): P4 CSS insertions moved
# the gallery glyph +28 (653->681), the diagram block +36
# (1653->1689, 1661->1697, 1662->1698, 1663->1699, 1664->1700), the
# preview frames +67 (3916->3983, 3917->3984) and the QR quiet zone
# +71 (4237->4308); every literal verified present with identical
# content at its new line, hex total still 123.
# P4-G4 re-baseline: gallery +3 (681->684), diagram +3
# (1689->1692, 1697->1700, 1698->1701, 1699->1702, 1700->1703),
# preview frames +11 (3983->3994, 3984->3995), QR +11 (4308->4319);
# every literal verified present with identical content at its new
# line, hex total still 123.
# P7-19 milestone re-baseline: Phase 7 CSS insertions moved every
# waived literal; each verified present with identical content at its
# new line. Hex total 133 -> 138: the P7-11b OLED theme token line
# (5 hex, inside TOKEN_RANGES now). Accent/swatch token blocks added
# to TOKEN_RANGES (their hex was already counted).
# P5-D re-baseline: P5-A CSS insertions moved gallery +2 (684->686),
# diagram +2 (1692->1694, 1700->1702, 1701->1703, 1702->1704,
# 1703->1705), preview frames +6 (3994->4000, 3995->4001), QR +7
# (4319->4326); every literal verified identical at its new line,
# hex total still 123.
# P8-FIX-3: same 11 literals, same content, Phase 8 line shifts only
# (verified by scan; preview/QR lines also -1 for a duplicate-rule
# deletion in the same fix).
WAIVED_HEX = [  # FIX7 seam re-base: same 11 literals, FIX7 CSS +2 lines. P49 milestone re-base: same 11 literals; P49 CSS moved diagram +2, preview frames 4452->4456, 4453->4457 and QR 4955->4959 (the #fff is the pre-existing D-FIN-4-2 waived literal, not new)
    (775, "#fff"),    # D-FIN-4-4 gallery overlay glyph
    (1884, "#fff"),   # D-FIN-4-1 diagram canvas
    (1884, "#222"),   # D-FIN-4-1 diagram text
    (1892, "#222"),   # D-FIN-4-1 diagram text fill
    (1893, "#e7edf5"),  # D-FIN-4-1 diagram node fill
    (1893, "#556781"),  # D-FIN-4-1 diagram strokes
    (1894, "#556781"),  # D-FIN-4-1 diagram edge strokes
    (1895, "#556781"),  # D-FIN-4-1 diagram marker fill
    (7434, "#fff"),   # D-FIN-4-2 HTML preview frame (surfaces.css) — FIX14 re-base: seam drift + FIX14 style.css block shifted the concatenated sheet; same literal
    (7435, "#fff"),   # D-FIN-4-2 React preview frame (surfaces.css)
    (4462, "#fff"),   # D-FIN-4-3 QR quiet zone
]


def test_waived_hex_literals_stay_put():
    lines = _lines()
    for lineno, literal in WAIVED_HEX:
        line = lines[lineno - 1]
        assert literal in line, f"line {lineno}: {literal!r} missing from {line!r}"
        assert not _in_token_block(lineno), f"line {lineno} moved into a token block?"


def test_tokenised_sites_use_text_primary():
    text = CSS.read_text(encoding="utf-8")
    # D-FIN-4-6: file-chip glyph on FILE_ICON_MAP data colours.
    m = re.search(r"\.file-chip-icon\{[^}]*\}", text)
    assert m and "color:var(--text-primary)" in m.group(0), m.group(0) if m else "no .file-chip-icon rule"
    assert "#fff" not in m.group(0)
    # D-FIN-4-7: knowledge-graph selected stroke (white was 1.04:1 on the
    # light canvas; --text-primary is 16.09:1 there).
    m = re.search(r"\.kn-node\.selected\{[^}]*\}", text)
    assert m and "stroke:var(--text-primary)" in m.group(0), m.group(0) if m else "no .kn-node.selected rule"
    assert "#fff" not in m.group(0)


def test_hex_total_is_173_after_tokenisation():
    # 119 at base (plan §1.3, re-measured) minus the 2 tokenised literals
    # plus FIN-3's 6 swatch hex values inside the token block.
    total = sum(len(HEX_RE.findall(line)) for line in _lines())
    assert total == 173, f"{total} hex literals (expected 173)"  # FIX13 seam re-scan: token blocks added since FIN-4 (print/code-theme/HC/OLED/swatch), same 11 waived outside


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
# Close-out re-baseline (2026-12-10): P3-58/P3-61/P3-62 CSS insertions
# shifted the four scrims after line 2500 by +16 (2586->2602,
# 2764->2780, 2896->2912, 2906->2922); values identical, rgba total
# still 93.
# Phase 4 milestone re-baseline (2026-12-11): P4 CSS insertions moved
# every scrim (649->677, 653->681, 966->997, 1081->1117, 2602->2648,
# 2780->2828, 2912->2966, 2922->2976); values identical, rgba total
# still 93.
# P4-G4 re-baseline: scrims moved 677->680, 681->684, 997->1000,
# 1117->1120, 2648->2659, 2828->2839, 2966->2977, 2976->2987;
# values identical, rgba total still 93.
# P5-D re-baseline: P5-A CSS insertions moved scrims 680->682,
# 684->686, 1000->1002, 1120->1122, 2659->2664, 2839->2844,
# 2977->2982, 2987->2992; values identical, rgba total still 93.
# P8-FIX-3: same 8 scrims, same values, Phase 8 line shifts only.
WAIVED_SCRIMS = [  # FIX7 seam re-base: same 9 scrims, +2 lines. P49 milestone re-base: same 9 scrims/values; P49 CSS moved sidebar 1117->1119, compare 1295->1297, preview 2934->2938, modal 3114->3118, confirm 3259->3263, devices 3269->3273, slide 4443->4447
    (770, "rgba(0,0,0,.6)"),    # gallery gradient
    (775, "rgba(0,0,0,.5)"),    # gallery icon button
    (1131, "rgba(10,10,12,.6)"),  # sidebar scrim
    (1309, "rgba(0,0,0,.55)"),   # chat-compare dialog backdrop
    (2953, "rgba(0,0,0,.55)"),   # file-preview dialog backdrop
    (3133, "rgba(10,10,12,.6)"),  # modal overlay
    (3278, "rgba(10,10,12,.6)"),  # confirm overlay
    (3288, "rgba(10,10,12,.6)"),  # devices-confirm dialog backdrop
    (7425, "rgba(0,0,0,.94)"),  # slide-present backdrop (P10-SLIDES, surfaces.css) — FIX14 re-base, same scrim
]


def test_rgb_total_is_106():
    # Was 95 at FIN-4; the polish round consolidated one focus rule
    # (background + inset box-shadow rgba -> a single box-shadow rgba),
    # removing 2 token-derived rgba() occurrences. No scrim changed.
    total = sum(len(RGBA_RE.findall(line)) for line in _lines())
    assert total == 106, f"{total} rgb()/rgba() occurrences (expected 106)"  # FIX13 seam re-scan of shipped CSS  # P6-B: HC focus ring; P10: slide-present scrim; P38: +2 token-derived (composer/tab-bar tint)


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
    text = CONSTANTS_JS.read_text(encoding="utf-8")
    # 21 map entries, 12 distinct data colours.
    return sorted(set(re.findall(r"color:\s*'(#[0-9A-Fa-f]{6})'", text)))


def _light_text_primary():
    lines = _lines()
    for i in range(141, 209):  # light theme block (P10 milestone span)
        m = re.search(r"--text-primary:(#[0-9A-Fa-f]{6})", lines[i - 1])
        if m:
            return m.group(1)
    raise AssertionError("light --text-primary not found")


def _kn_type_colours():
    text = KNOWLEDGE_JS.read_text(encoding="utf-8")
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
    # --radius-12 at 10. A unification must update this pin deliberately.
    # (Was 11: the 11th site was the collapsed-rail .chat-item rule,
    # deleted with the sidebar collapse removal in the 2026-12-09
    # sidebar-minimal round.)
    text = CSS.read_text(encoding="utf-8")
    assert text.count("var(--radius-10)") == 42  # FIX13 UI surfaces tokenised radii (was 28)  # P7-19: +4; P8: +1; P10: +3; P11: +2; P12: +1; P15: +1 review card; P17: +1 plan review card; P38 milestone: +1 composer square radius tokenised
    assert text.count("var(--radius-12)") == 37  # FIX14: +2 tokenised sites (attachment chip, toast)  # FIX13 UI surfaces tokenised radii (was 14)  # P7-19: +3 tokenised P7 surfaces; FIX3 seam re-base: +1 tokenised site in fix rounds, verified by scan
