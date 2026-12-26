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

Deliberate residuals (recorded, not claimed): none for type/spacing —
2026-12-06 P0 leftovers (SG-0031, D-P0X-1–D-P0X-4) defined the semantic
type scale (role-named `--text-*` tokens) and the 2px-grid spacing scale
(`--space-N = N×2px` + `--space-px:1px`) and migrated every remaining
font-size literal and literal spacing value in the stylesheet and in JS
inline styles to them. The only literals the guard still allows are
`em` font-sizes (relative-to-parent by design: heading `#` anchors,
inline code, external-link indicator) and `em` list indents
(`padding-inline-start`, proportional by design) — both allowlisted
below with their justification. The 49 overridable THEME_TOKENS in
`shared/theme_tokens.js` are the grouped set FIN-1 defined (D-FIN-1-1):
accent, surfaces, text, borders, semantic, code chrome, radius. The
type/spacing tokens are internal, in `:root`, like `--text-xs`/`--text-sm`
before them — D-P0X-3's "13 tokens are NOT extended" line was superseded
for the token count only by the plan-delegated FIN-1 decision; its
substance (type/spacing/layout tokens stay internal) is unchanged.
"""
from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
class _ShippedCss:
    """style.css + surfaces.css in cascade order (FIX13 seam split:
    surface styles lazy-load async; the audit covers all shipped CSS)."""

    def is_file(self):
        base = _ROOT / "mainfiles" / "frontend" / "css"
        return (base / "style.css").is_file() and (base / "surfaces.css").is_file()

    def read_text(self, encoding="utf-8"):
        base = _ROOT / "mainfiles" / "frontend" / "css"
        return ((base / "style.css").read_text(encoding=encoding)
                + (base / "surfaces.css").read_text(encoding=encoding))


CSS = _ShippedCss()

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
        # SG-0031 type scale (D-P0X-1): role-named tokens in shared :root.
        "--text-micro", "--text-label", "--text-meta", "--text-body",
        "--text-base", "--text-title", "--text-heading", "--text-display",
        "--text-hero", "--text-prose", "--text-prose-h1", "--text-prose-h2",
        "--text-prose-h3", "--text-prose-h4", "--text-prose-h5",
        "--text-prose-h6",
    ],
    "elevation": ["--shadow-1", "--shadow-2", "--shadow-3"],
    "border": ["--border", "--border-strong", "--border-soft"],
    "radius": [
        "--radius-xs", "--radius-sm", "--radius-md", "--radius-lg",
        "--radius-xl",
    ],
    # SG-0031 spacing scale (D-P0X-2): 2px grid --space-N = N×2px, plus
    # the --space-px hairline exception.
    "spacing": [
        "--space-px", "--space-1", "--space-2", "--space-3", "--space-4",
        "--space-5", "--space-6", "--space-7", "--space-8", "--space-9",
        "--space-10", "--space-11", "--space-12", "--space-13", "--space-14",
        "--space-15", "--space-16", "--space-18", "--space-20", "--space-24",
        "--sidebar-w",
    ],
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
#   #f5efe4 — slide-present bar text on the theme-independent
#     rgba(0,0,0,.94) presentation scrim (allowlisted below); a theme
#     token would go dark-on-black in the dark theme (RK-E).
HEX_ALLOWLIST = {
    "#fff": (
        "gallery-item-actions", "diagrams-preview", "file-chip-icon",
        "kn-node.selected", "create-html-frame", "qr-wrap",
    ),
    "#222": ("diagrams-preview",),
    "#556781": ("diagrams-preview",),
    "#e7edf5": ("diagrams-preview",),
    "#f5efe4": ("slide-present-bar",),
}

# Literal rgba() scrims: theme-independent overlay dimming (dialog
# backdrops, modal scrims, gallery scrim, image fade, slide-present
# backdrop P10-SLIDES). All other rgba()
# literals must be token-derived (rgba(var(--...-rgb), ...)).
RGBA_ALLOWLIST = {
    "rgba(0,0,0,.5)", "rgba(0,0,0,.55)", "rgba(0,0,0,.6)",
    "rgba(10,10,12,.6)", "rgba(0,0,0,.94)",
}

# Border-radius literals allowed outside token blocks: pill (999px),
# circle (50%), square (0), and hairline / one-off component rounding
# (1-4px, 7px, 10-14px, 18px). 6px and 8px are the token scale
# (--radius-xs / --radius-sm).
RADIUS_ALLOWLIST = {
    "0", "1px", "2px", "3px", "4px", "7px", "10px", "11px", "12px",
    "13px", "14px", "18px", "50%", "999px",
    # P16-UI9: the hand-drawn chalk-arc / diya-flame loading mark
    # (P15 design refs) is an uneven blob shape, not a corner radius;
    # these percentages are the shape itself and cannot be a token.
    "38%", "45%", "46%", "48%", "52%", "54%", "55%", "62%", "/",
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
        if re.match(r"\s*(:root|\[data-theme|body\[data-code-theme)", lines[i]):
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
        # Selector may be combined: [data-theme="dark"],[data-theme="oled"]{
        if re.match(rf"\s*\[data-theme=\"{theme}\"\]\s*[,{{]", line):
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
            for raw_value in m.group(1).split():
                value = raw_value.strip().rstrip(",")
                if value.startswith("var(--radius"):
                    continue
                # P7-UI-1: semantic panel alias of --radius-md.
                if value.startswith("var(--panel-radius"):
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


# --- SG-0031 type + spacing scales (D-P0X-1–D-P0X-4, 2026-12-06) ---------

# Pinned :root values for the role-named type scale. Fixed steps carry
# the --u interface-size scale (P51B87-C re-pin: base px unchanged,
# --u defaults to 1); fluid Markdown tokens hold clamp values verbatim.
TYPE_SCALE = {
    "--text-micro": "calc(9px*var(--u))",
    "--text-label": "calc(11px*var(--u))",  # P11-UI4 comfort floor
    "--text-xs": "calc(11px*var(--u))",
    "--text-meta": "calc(12px*var(--u))",
    "--text-sm": "calc(13px*var(--u))",
    "--text-body": "calc(14px*var(--u))",
    "--text-base": "calc(15px*var(--u))",
    "--text-title": "calc(17px*var(--u))",
    "--text-heading": "calc(20px*var(--u))",
    "--text-display": "calc(24px*var(--u))",
    "--text-hero": "calc(32px*var(--u))",
    "--text-prose": "clamp(13px, 14.5px + 0.25vw, 16px)",
    "--text-prose-h1": "clamp(1.75rem, 1.6rem + 1.5vw, 2.5rem)",
    "--text-prose-h2": "clamp(1.5rem, 1.35rem + 1vw, 2rem)",
    "--text-prose-h3": "clamp(1.25rem, 1.15rem + 0.75vw, 1.5rem)",
    "--text-prose-h4": "clamp(1.1rem, 1.05rem + 0.5vw, 1.25rem)",
    "--text-prose-h5": "clamp(1rem, 0.98rem + 0.25vw, 1.1rem)",
    "--text-prose-h6": "clamp(0.95rem, 0.93rem + 0.1vw, 1rem)",
}

# Spacing scale (D-P0X-2): --space-N = N*2px, plus the --space-px hairline.
SPACE_STEPS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 24]

# font-size `em` values are relative-to-parent by design (heading `#`
# anchors, inline code, external-link indicator) — never absolute literals.
# Suite X: .85em link-host and .9em removed-form note are
# the same relative-to-parent family (blind-approval
# surfaces); the capture below must see the leading dot.
EM_FONT_SIZE_ALLOWLIST = {"0.85em", "0.87em", "0.7em", "0.9em"}

# `em` spacing is allowed only for padding-inline-start (proportional list
# indents: .chat-find-dialog ol, .msg-prompt-sources ul, .chat-budget-dialog
# ul) — every other spacing value must be a token, 0, auto, or calc().
EM_SPACING_PROPERTY = "padding-inline-start"

FONT_SIZE_RE = re.compile(r"font-size\s*:\s*([^;}{]+)")
FONT_SHORTHAND_RE = re.compile(r"(?<![A-Za-z0-9_-])font\s*:\s*([^;}{]+)")
SPACING_PROP_RE = re.compile(
    r"(?<![A-Za-z0-9_-])((?:padding|margin|gap|row-gap|column-gap)"
    r"(?:-(?:top|right|bottom|left|block|inline))?(?:-(?:start|end))?)"
    r"\s*:\s*([^;}{]+)")
ABS_LENGTH_RE = re.compile(r"\d+(?:\.\d+)?(?:px|rem)")
JS_DIR = _ROOT / "mainfiles" / "frontend" / "js"


def _css_without_comments():
    """Stylesheet text with /* */ comment bodies blanked (newlines kept,
    so line numbers still match _read())."""
    text = CSS.read_text(encoding="utf-8")

    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))

    return re.sub(r"/\*.*?\*/", blank, text, flags=re.S)


def _read_lines():
    return _css_without_comments().split("\n")


def test_font_size_outside_token_blocks_is_token_or_relative_em():
    lines = _read_lines()
    token_lines = _token_blocks(lines)
    violations = []
    for i, line in enumerate(lines):
        if i in token_lines or "font-size" not in line:
            continue
        for m in FONT_SIZE_RE.finditer(line):
            value = m.group(1).strip()
            # A token (optionally in calc() with --font-scale, optionally
            # !important) carries no absolute length.
            if ABS_LENGTH_RE.search(value):
                violations.append(
                    f"line {i + 1}: font-size literal in: {line.strip()[:120]}"
                )
            elif re.search(r"(?:\d+(?:\.\d+)?|\.\d+)em", value):
                em = re.search(
                    r"(?:\d+(?:\.\d+)?|\.\d+)em", value).group(0)
                if em.startswith("."):
                    em = "0" + em
                if em not in EM_FONT_SIZE_ALLOWLIST:
                    violations.append(
                        f"line {i + 1}: unallowlisted em font-size {em!r} in: "
                        f"{line.strip()[:120]}"
                    )
    assert not violations, (
        "font-size literals outside token blocks (use var(--text-*) or an "
        "allowlisted relative em):\n" + "\n".join(violations)
    )


def test_font_shorthand_sizes_are_tokens():
    lines = _read_lines()
    token_lines = _token_blocks(lines)
    violations = []
    for i, line in enumerate(lines):
        if i in token_lines:
            continue
        for m in FONT_SHORTHAND_RE.finditer(line):
            value = m.group(1)
            if ABS_LENGTH_RE.search(value):
                violations.append(
                    f"line {i + 1}: font shorthand literal in: "
                    f"{line.strip()[:120]}"
                )
    assert not violations, (
        "font: shorthand with a literal size outside token blocks (use "
        "var(--text-*)):\n" + "\n".join(violations)
    )


def test_spacing_outside_token_blocks_is_token():  # noqa: PLR0912 — one branch per token form
    lines = _read_lines()
    token_lines = _token_blocks(lines)
    violations = []
    for i, line in enumerate(lines):
        if i in token_lines or line.strip().startswith("@page"):
            continue  # @page margin is the print page margin, not spacing
        for m in SPACING_PROP_RE.finditer(line):
            prop, value = m.group(1), m.group(2)
            # Any var(--...) reference is token-derived (e.g. --space-*,
            # or the component-scoped --code-gutter set by markdown.js);
            # a var() WITH a literal fallback would leave the literal in
            # `rest` and still fail the check below.
            rest = re.sub(r"var\(--[\w-]+\)", "", value)
            # env(safe-area-inset-*) is a device inset, not design
            # spacing (P7-2b mobile checklist) — strip it and the calc
            # '+' that joins it to a token.
            if "env(safe-area-inset-" in rest:
                rest = re.sub(r"env\(safe-area-inset-[\w-]+\)", "", rest)
                rest = rest.replace("+", " ")
            rest = rest.replace("!important", "")
            if prop == EM_SPACING_PROPERTY:
                rest = re.sub(r"\d+(?:\.\d+)?em", "", rest)
            elif re.search(r"\d+(?:\.\d+)?em", rest):
                violations.append(
                    f"line {i + 1}: em spacing outside {EM_SPACING_PROPERTY} "
                    f"in: {line.strip()[:120]}"
                )
                continue
            if ABS_LENGTH_RE.search(rest):
                violations.append(
                    f"line {i + 1}: spacing literal in: {line.strip()[:120]}"
                )
                continue
            # What remains may only be 0, auto, calc(var * -1), or a
            # viewport-relative vh/dvh value (welcome-screen vertical
            # rhythm — proportional by design, like em).
            # D-POL-2 (R-28, Wave 1 re-pin): an integer multiple of a
            # spacing token — calc(var(--space-*) * N) — is token-derived
            # too; the value still comes entirely from the token scale.
            space_multiple = bool(re.search(r"calc\(var\(--space-", value))
            # P51B87-C: min(token, calc(var(--space-px) * N)) phone caps
            # are token-derived too; strip min( like calc(.
            rest2 = re.sub(r"(?:calc|min)\s*\(", "", rest).replace(")", "")
            rest2 = rest2.replace("*", "")
            # P10-DESIGN: a spacing token divided by a component scale
            # var (poster canvas zoom) is token-derived too — the value
            # still comes entirely from the token scale.
            if re.search(r"calc\(var\(--space-[\w-]+\)\s*/\s*var\(--[\w-]+\)\)", value):
                rest2 = rest2.replace("/", " ")
            # P31 seam: calc(var(--space-*) + var(--space-*)) is
            # likewise entirely token-derived (approval strip offset).
            if len(re.findall(r"var\(--space-[\w-]+\)", value)) >= 2:
                # P51B87-C: the "-" twin (composer wrap inset) likewise.
                rest2 = rest2.replace("+", " ").replace("-", " ")
            for token in rest2.replace(",", " ").split():
                if token in {"0", "auto", "-1"}:
                    continue
                if space_multiple and re.fullmatch(r"\d+", token):
                    continue
                if re.fullmatch(r"\d+(?:\.\d+)?(?:vh|dvh)", token):
                    continue
                violations.append(
                    f"line {i + 1}: non-token spacing remainder "
                    f"{token!r} in: {line.strip()[:120]}"
                )
    assert not violations, (
        "spacing literals outside token blocks (use var(--space-*), 0, "
        "auto, calc(var(--space-*) * -1), or calc(var(--space-*) * N)):\n" + "\n".join(violations)
    )


def test_type_and_spacing_scale_values():
    lines = _read_lines()
    root = _shared_root_tokens(lines)
    assert root, "no shared :root block found"
    # Pin the :root definitions (name -> value) for the type scale.
    # P7-UI-1: scope to the bare :root block — body[data-density]
    # blocks deliberately rescale --space-* below it.
    root_lines = []
    for i, line in enumerate(lines):
        if re.match(r"\s*:root\s*\{", line):
            depth = 0
            for j in range(i, len(lines)):
                depth += lines[j].count("{") - lines[j].count("}")
                root_lines.append(lines[j])
                if depth == 0 and j > i:
                    break
            break
    definitions = dict(re.findall(r"(--[\w-]+)\s*:\s*([^;}{]+);", "\n".join(root_lines)))
    for name, expected in TYPE_SCALE.items():
        assert name in definitions, f"missing type token {name} in :root"
        assert definitions[name].strip() == expected, (
            f"{name} is {definitions[name].strip()!r}, expected {expected!r}"
        )
    # The spacing grid rule: --space-N = N*2px, plus the hairline token.
    assert definitions.get("--space-px", "").strip() == "1px", (
        f"--space-px is {definitions.get('--space-px')!r}, expected '1px'"
    )
    for n in SPACE_STEPS:
        name = f"--space-{n}"
        expected = f"calc({n * 2}px*var(--u))"
        assert definitions.get(name, "").strip() == expected, (
            f"{name} is {definitions.get(name)!r}, expected {expected!r}"
        )
    # P7-UI-1: density actually rescales spacing — compact below the
    # base grid, roomy above it (data-density was stored-but-unconsumed).
    text = "\n".join(lines)
    for density, bound in (("compact", 16), ("roomy", 16)):
        m = re.search(
            rf'body\[data-density="{density}"\]\{{(.*?)\}}', text, re.S)
        assert m, f"no body[data-density={density!r}] block"
        space8 = re.search(r"--space-8\s*:\s*(\d+)px", m.group(1))
        assert space8, f"density {density} does not rescale --space-8"
        value = int(space8.group(1))
        assert (value < bound) if density == "compact" else (value > bound), (
            f"density {density} --space-8 is {value}px, expected "
            f"{'<' if density == 'compact' else '>'} {bound}px"
        )


def test_js_inline_styles_use_tokens():
    violations = []
    for path in sorted(JS_DIR.rglob("*.js")):
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r'style="([^"]*)"', text):
            style = m.group(1)
            for prop in re.finditer(
                    r"(font-size|padding|margin|gap)(?:-[a-z]+)?\s*:\s*([^;]+)",
                    style):
                if ABS_LENGTH_RE.search(prop.group(2)):
                    violations.append(
                        f"{path.relative_to(_ROOT).as_posix()}: inline style literal "
                        f"{prop.group(0)!r} in style={style!r}"
                    )
    assert not violations, (
        "inline style literals in JS (use var(--text-*) / var(--space-*)):\n"
        + "\n".join(violations)
    )
