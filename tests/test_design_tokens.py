"""SG-0028/SG-0031: design-token coverage for mainfiles/frontend/css/style.css.

Why: SG-0031 ("consistent semantic tokens for color, typography, elevation,
border, radius and spacing") and SG-0028 (ink/paper visual language) were
Partially implemented with only "complete visual acceptance is open" recorded
— no audit proved surfaces actually use the tokens. This test pins the
2026-12-05 P0 cluster A token audit:

- semantic tokens exist for all six categories in BOTH themes;
- every rendered colour outside a token-definition block derives from a
  token, or is on an explicit justified allowlist below (a new ad-hoc
  literal fails the test);
- every font-family outside token blocks is a token or the icon font;
- border-radius outside token blocks is a token or a pinned hairline /
  pill / circle value.

Deliberate residuals (recorded, not claimed): font-size literals (the
de-facto 10-24px type scale is not yet a token scale) and literal spacing
(padding/gap/margin px) are not migrated — see RESUME.md "December 5 P0
cluster A acceptance checklists" (SG-0031 stays Partially implemented).
"""
from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
CSS = _ROOT / "mainfiles" / "frontend" / "css" / "style.css"

# Tokens that must exist in BOTH the light and the dark theme block, by
# category (SG-0031: color, typography, elevation, border, radius, spacing).
REQUIRED_TOKENS = {
    "color": [
        "--accent", "--bg-base", "--bg-surface", "--bg-elevated",
        "--bg-elevated-2", "--border", "--border-strong", "--border-soft",
        "--text-primary", "--text-secondary", "--text-tertiary",
        "--success", "--warning", "--danger", "--info",
        "--success-bg", "--warning-bg", "--danger-bg",
    ],
    "typography": [
        "--font-display", "--font-body", "--font-mono", "--text-xs", "--text-sm",
    ],
    "elevation": ["--shadow-1", "--shadow-2", "--shadow-3"],
    "border": ["--border", "--border-strong", "--border-soft"],
    "radius": [
        "--radius-xs", "--radius-sm", "--radius-md", "--radius-lg",
        "--radius-xl",
    ],
    "spacing": ["--space-1", "--space-2", "--space-3", "--sidebar-w"],
}

# Hex literals allowed outside token blocks, with the selector context that
# justifies each one. Anything else is an ad-hoc colour and fails.
#   #fff — white glyph/canvas where the background is theme-independent:
#     * white icon on a dark gallery scrim, white glyph on a saturated
#       JS-set file-type chip, white selection ring on coloured diagram
#       nodes, white canvas for diagram SVG / HTML-artifact preview,
#       white QR-code background (scannability).
#   #222 / #556781 / #e7edf5 — the diagram SVG content palette
#     (Mermaid-style node fill/stroke/text), rendered identically in both
#     themes because the diagram canvas is a white page.
HEX_ALLOWLIST = {
    "#fff": (
        "gallery-item-actions", "diagrams-preview", "file-chip-icon",
        "kn-node.selected", "create-html-frame", "qr-wrap",
    ),
    "#222": ("diagrams-preview",),
    "#556781": ("diagrams-preview",),
    "#e7edf5": ("diagrams-preview",),
}

# Literal rgba() scrims: theme-independent overlay dimming (dialog
# backdrops, modal scrims, gallery scrim, image fade). All other rgba()
# literals must be token-derived (rgba(var(--...-rgb), ...)).
RGBA_ALLOWLIST = {
    "rgba(0,0,0,.5)", "rgba(0,0,0,.55)", "rgba(0,0,0,.6)",
    "rgba(10,10,12,.6)",
}

# Border-radius literals allowed outside token blocks: pill (999px),
# circle (50%), square (0), and hairline / one-off component rounding
# (1-4px, 7px, 10-14px, 18px). 6px and 8px are the token scale
# (--radius-xs / --radius-sm).
RADIUS_ALLOWLIST = {
    "0", "1px", "2px", "3px", "4px", "7px", "10px", "11px", "12px",
    "13px", "14px", "18px", "50%", "999px",
}

HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b")
RGBA_RE = re.compile(r"rgba?\(([^)]*)\)")
FONT_FAMILY_RE = re.compile(r"font-family\s*:\s*([^;}{]+)")
RADIUS_RE = re.compile(r"border-radius\s*:\s*([^;}{]+)")


def _token_blocks(lines):
    """Line indexes belonging to a token-definition block.

    A block starts on a line whose selector is :root... or
    [data-theme... and ends at its matching close brace.
    """
    inside = set()
    i = 0
    while i < len(lines):
        if re.match(r"\s*(:root|\[data-theme)", lines[i]):
            depth = 0
            j = i
            while j < len(lines):
                depth += lines[j].count("{") - lines[j].count("}")
                inside.add(j)
                if depth == 0 and j > i:
                    break
                j += 1
            i = j
        i += 1
    return inside


def _theme_block_tokens(lines, theme):
    """Token names defined in the [data-theme="<theme>"] block."""
    tokens = set()
    for i, line in enumerate(lines):
        if re.match(rf"\s*\[data-theme=\"{theme}\"\]\s*\{{", line):
            depth = 0
            j = i
            while j < len(lines):
                depth += lines[j].count("{") - lines[j].count("}")
                for m in re.finditer(r"(--[\w-]+)\s*:", lines[j]):
                    tokens.add(m.group(1))
                if depth == 0 and j > i:
                    break
                j += 1
            return tokens
    return tokens


def _shared_root_tokens(lines):
    """Token names defined in the bare :root block (theme-independent)."""
    for i, line in enumerate(lines):
        if re.match(r"\s*:root\s*\{", line):
            tokens = set()
            depth = 0
            j = i
            while j < len(lines):
                depth += lines[j].count("{") - lines[j].count("}")
                for m in re.finditer(r"(--[\w-]+)\s*:", lines[j]):
                    tokens.add(m.group(1))
                if depth == 0 and j > i:
                    break
                j += 1
            return tokens
    return set()


def _read():
    assert CSS.is_file(), f"missing stylesheet: {CSS}"
    return CSS.read_text(encoding="utf-8").split("\n")


def test_semantic_tokens_exist_in_both_themes():
    lines = _read()
    # --success-bg / --warning-bg / --danger-bg live in the shared :root
    # block (same value in both themes); everything else must be defined
    # per theme.
    shared = _shared_root_tokens(lines)
    for theme in ("light", "dark"):
        tokens = _theme_block_tokens(lines, theme) | shared
        assert tokens, f"no [data-theme={theme!r}] block found"
        for category, names in REQUIRED_TOKENS.items():
            missing = [n for n in names if n not in tokens]
            assert not missing, (
                f"{theme} theme is missing {category} tokens: {missing}"
            )


def test_colours_outside_token_blocks_are_token_derived_or_allowlisted():
    lines = _read()
    token_lines = _token_blocks(lines)
    violations = []
    for i, line in enumerate(lines):
        if i in token_lines:
            continue
        # A literal may sit on a continuation line of a rule whose
        # selector is one or two lines above (e.g. .file-chip-icon).
        context = " ".join(lines[max(0, i - 2):i + 1])
        for m in HEX_RE.finditer(line):
            literal = m.group(0).lower()
            contexts = HEX_ALLOWLIST.get(literal)
            if contexts is None or not any(c in context for c in contexts):
                violations.append(
                    f"line {i + 1}: ad-hoc hex {literal} in: {line.strip()[:120]}"
                )
        for m in RGBA_RE.finditer(line):
            body = m.group(0)
            normalised = re.sub(r"\s+", "", body)
            if "var(--" in body:
                continue  # token-derived, e.g. rgba(var(--accent-rgb), .3)
            if normalised in RGBA_ALLOWLIST:
                continue  # justified overlay scrim
            violations.append(
                f"line {i + 1}: ad-hoc {body} in: {line.strip()[:120]}"
            )
        # color-mix() must mix tokens (or transparent), never literals.
        for m in re.finditer(r"color-mix\([^;]*\)", line):
            body = m.group(0)
            if HEX_RE.search(body) or re.search(
                r"rgba?\((?![^)]*var\(--)[^)]*\)", body
            ):
                violations.append(
                    f"line {i + 1}: color-mix with a literal colour in: "
                    f"{line.strip()[:120]}"
                )
    assert not violations, (
        "ad-hoc colours outside token blocks (replace with a semantic "
        "token or add a justified allowlist entry):\n" + "\n".join(violations)
    )


def test_font_family_outside_token_blocks_is_token_or_icon_font():
    lines = _read()
    token_lines = _token_blocks(lines)
    violations = []
    for i, line in enumerate(lines):
        if i in token_lines or "font-family" not in line:
            continue
        for m in FONT_FAMILY_RE.finditer(line):
            value = m.group(1)
            if "var(--font" in value or value.strip() == "inherit":
                continue
            if "Font Awesome 6 Free" in value:
                continue  # icon glyphs, not text typography
            violations.append(
                f"line {i + 1}: font-family {value.strip()!r} in: "
                f"{line.strip()[:120]}"
            )
    assert not violations, (
        "font-family literals outside token blocks (use var(--font-*) or "
        "inherit):\n" + "\n".join(violations)
    )


def test_border_radius_outside_token_blocks_is_token_or_pinned():
    lines = _read()
    token_lines = _token_blocks(lines)
    violations = []
    for i, line in enumerate(lines):
        if i in token_lines or "border-radius" not in line:
            continue
        for m in RADIUS_RE.finditer(line):
            for value in m.group(1).split():
                value = value.strip().rstrip(",")
                if value.startswith("var(--radius"):
                    continue
                if value in RADIUS_ALLOWLIST:
                    continue
                violations.append(
                    f"line {i + 1}: border-radius {value!r} in: "
                    f"{line.strip()[:120]}"
                )
    assert not violations, (
        "border-radius literals outside token blocks (use a --radius-* "
        "token or add a pinned value with justification):\n"
        + "\n".join(violations)
    )
