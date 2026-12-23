"""SG-0507/0508/0509/0510/0523/0525/0526/0527/0529: UI-polish token pins.

Why: the 298-partials audit left these rows Partial on one generic layout
record ("common layouts are checked ... but broader UI coverage /
interaction paths remain open"). The D-UI decisions (RESUME.md, fourteenth
batch) bound each row with a stated acceptance; this file pins the
deterministic half of it straight from ``style.css`` so a regression fails
without a browser:

- WCAG AA contrast (4.5:1 normal text, 3:1 large text / UI) for every text
  token on every surface token, in BOTH themes, plus the blue/teal accent
  variants (D-UI-11). The light default amber accent used to fail:
  #B8651B was 3.79:1 on paper and 4.08:1 for on-accent text on it; it is
  now #96501A (5.38:1 / 5.80:1) with accent-soft #7A4212 keeping a darker
  hover step. ``text-disabled`` is exempt (disabled controls are excluded
  from WCAG contrast) and is asserted as such, not as passing.
- the citation hover background (was ``var(--accent-soft)``: 1.08:1 light /
  1.38:1 dark with secondary text — effectively invisible) and the clarify
  hover text (was ink on accent, 3.93:1) fixes.
- the type scale, reading width, spacing scale and message-actions reveal
  rule the browser checks measure computed styles against.

The browser half lives in ``tests/e2e/verify_workspace_tabs.py``
(``verify_ui_polish_*``); this file is the no-browser pin.
"""
from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
CSS = _ROOT / "mainfiles" / "frontend" / "css" / "style.css"


def _block(css: str, start_marker: str) -> dict[str, str]:
    start = css.index(start_marker)
    open_brace = css.index("{", start)
    depth = 0
    for i in range(open_brace, len(css)):
        if css[i] == "{":
            depth += 1
        elif css[i] == "}":
            depth -= 1
            if depth == 0:
                body = css[open_brace + 1 : i]
                break
    else:  # pragma: no cover - malformed CSS
        raise AssertionError(f"unbalanced block after {start_marker!r}")
    return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body))


def _luminance(hex_color: str) -> float:
    h = hex_color.strip().lstrip("#")
    assert len(h) == 6, hex_color
    rgb = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _ratio(fg: str, bg: str) -> float:
    light, dark = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _themes() -> dict[str, dict[str, str]]:
    css = CSS.read_text(encoding="utf-8")
    return {
        "light": _block(css, '[data-theme="light"]'),
        "dark": _block(css, '[data-theme="dark"]'),
    }


# (foreground token, background token, minimum ratio, why)
AA_TEXT_PAIRS = [
    ("--text-primary", "--bg-base", 4.5),
    ("--text-primary", "--bg-surface", 4.5),
    ("--text-primary", "--bg-elevated", 4.5),
    ("--text-primary", "--user-bubble", 4.5),
    ("--text-secondary", "--bg-base", 4.5),
    ("--text-secondary", "--bg-surface", 4.5),
    ("--text-secondary", "--bg-elevated", 4.5),
    ("--text-tertiary", "--bg-base", 4.5),
    ("--text-tertiary", "--bg-surface", 4.5),
    ("--text-tertiary", "--bg-elevated", 4.5),
    ("--accent", "--bg-base", 4.5),
    ("--accent", "--bg-surface", 4.5),
    ("--accent", "--bg-elevated", 4.5),
    ("--accent-soft", "--bg-base", 4.5),
    ("--on-accent", "--accent", 4.5),
    ("--success", "--bg-base", 4.5),
    ("--warning", "--bg-base", 4.5),
    ("--danger", "--bg-base", 4.5),
    ("--info", "--bg-base", 4.5),
    ("--reasoning", "--bg-base", 4.5),
]


def test_text_tokens_meet_wcag_aa_in_both_themes():
    for theme, tokens in _themes().items():
        for fg_token, bg_token, minimum in AA_TEXT_PAIRS:
            ratio = _ratio(tokens[fg_token], tokens[bg_token])
            assert ratio >= minimum, (
                f"{theme}: {fg_token} ({tokens[fg_token]}) on {bg_token} "
                f"({tokens[bg_token]}) is {ratio:.2f}:1, below WCAG AA {minimum}:1"
            )


def test_disabled_text_is_recorded_exempt_not_passing():
    # Disabled controls are excluded from WCAG contrast; the exemption is
    # deliberate and must stay visible here rather than silently passing.
    for theme, tokens in _themes().items():
        ratio = _ratio(tokens["--text-disabled"], tokens["--bg-base"])
        assert ratio < 4.5, f"{theme}: disabled text unexpectedly passes AA ({ratio:.2f}:1)"
        assert ratio >= 3.0, f"{theme}: disabled text is below even the 3:1 floor ({ratio:.2f}:1)"


def test_light_accent_values_are_the_aa_fixed_ones():
    tokens = _themes()["light"]
    # P9 paper theme deepened the amber further (marigold-deep from
    # the chalk artwork); AA ratios below are the real pin.
    assert tokens["--accent"] == "#8A4B12"
    assert tokens["--accent-rgb"] == "138,75,18"
    assert tokens["--accent-soft"] == "#74400F"
    # The fixed accent is strictly darker than the old failing #B8651B and
    # the hover step stays strictly darker than the accent itself.
    assert _luminance(tokens["--accent-soft"]) < _luminance(tokens["--accent"])
    assert _ratio(tokens["--accent"], tokens["--bg-base"]) >= 4.5
    assert _ratio(tokens["--on-accent"], tokens["--accent"]) >= 4.5


def test_accent_variants_meet_wcag_aa():
    css = CSS.read_text(encoding="utf-8")
    paper = _themes()["light"]["--bg-base"]
    ink_base = _themes()["dark"]["--bg-base"]
    for variant, base in (("blue", paper), ("teal", paper)):
        tokens = _block(css, f'[data-accent="{variant}"]')
        assert _ratio(tokens["--accent"], base) >= 4.5, variant
        assert _ratio(tokens["--on-accent"], tokens["--accent"]) >= 4.5, variant
    for variant in ("blue", "teal"):
        tokens = _block(css, f'[data-theme="dark"]:not([data-high-contrast])[data-accent="{variant}"]')
        assert _ratio(tokens["--accent"], ink_base) >= 4.5, variant
        assert _ratio(tokens["--on-accent"], tokens["--accent"]) >= 4.5, variant


def test_citation_hover_and_clarify_hover_are_readable():
    css = CSS.read_text(encoding="utf-8")
    hover = re.search(r"\.citation-item:hover\s*\{([^}]*)\}", css)
    assert hover is not None
    assert "background:transparent" in hover.group(1)  # P51B89-C: flat citation list, transparent-output law
    assert "accent-soft" not in hover.group(1)
    clarify = re.search(
        r"\.clarification-card \.clarify-btn:hover:not\(:disabled\)\s*\{([^}]*)\}", css
    )
    assert clarify is not None
    assert "color:var(--on-accent)" in clarify.group(1).replace(" ", "")
    # The hover background is still the accent, so on-accent text on it must
    # pass AA in both themes (the accent itself is pinned above).
    for theme, tokens in _themes().items():
        assert _ratio(tokens["--on-accent"], tokens["--accent"]) >= 4.5, theme


def test_accent_text_on_accent_tints_uses_the_darker_step():
    # Small accent text on a 12-14% accent tint needs a derived step:
    # --accent-soft is a fixed hex that does not follow a custom accent,
    # so the three small-text-on-tint rules now use --accent-text
    # (color-mix: 30% accent + 70% text-primary, style.css P51B122-I),
    # which keeps the hue for any accent and passes AA with more margin
    # than --accent-soft did (light 9.0-9.3:1, dark 9.3-9.7:1 measured).
    css = CSS.read_text(encoding="utf-8")
    assert "--accent-text:color-mix(in srgb,var(--accent) 30%,var(--text-primary))" in css
    for pattern in (
        r"\.msg-agent-badge\{[^}]*color:var\(--accent-text\)",
        r"\.model-selector-btn \.reasoning-effort\{[^}]*color:var\(--accent-text\)",
        r"\.toggle-pill\.active\{[^}]*color:var\(--accent-text\)",
    ):
        assert re.search(pattern, css, re.S), pattern
    for theme, tokens in _themes().items():
        bg = tokens["--bg-base"]
        accent_text = _blend(tokens["--accent"], tokens["--text-primary"], 0.30)
        for alpha in (0.12, 0.14):
            tint = _blend(tokens["--accent"], bg, alpha)
            assert _ratio(accent_text, tint) >= 4.5, (theme, alpha)
            # The derived step must beat both the raw accent and the old
            # fixed --accent-soft on the tint, in both themes.
            assert _ratio(accent_text, tint) > _ratio(tokens["--accent"], tint)
            assert _ratio(accent_text, tint) > _ratio(tokens["--accent-soft"], tint)


def _blend(fg: str, bg: str, alpha: float) -> str:
    fh = [int(fg.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4)]
    bh = [int(bg.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4)]
    mixed = [round(f * alpha + b * (1 - alpha)) for f, b in zip(fh, bh, strict=False)]
    return "#{:02x}{:02x}{:02x}".format(*tuple(mixed))


def test_type_scale_is_declared():
    css = CSS.read_text(encoding="utf-8")
    # SG-0031 (D-P0X-1): the fluid sizes are tokenized now — the clamp
    # values live in the --text-prose* tokens (pinned by
    # tests/test_design_tokens.py), the rules reference the tokens.
    assert "font-size:calc(var(--text-base) * var(--font-scale))" in css  # body
    assert "line-height:1.55" in css
    # P38-CUSTOMIZE: line spacing is a setting; default token stays 1.7.
    assert "--line-height-prose:1.7" in css
    assert "font-size:calc(var(--text-body) * var(--font-scale)); line-height:var(--line-height-prose)" in css  # .msg-content
    assert "font-size: var(--text-prose)" in css  # .assistant-response
    assert ".assistant-response h1{font-size:var(--text-chat-h1);}" in css  # P51B89-C: chat scale
    assert ".assistant-response h2{font-size:var(--text-chat-h2);}" in css
    assert ".assistant-response h3{font-size:var(--text-chat-h3);}" in css
    assert ".assistant-response h6{font-size:var(--text-chat-h6);}" in css


def test_reading_width_and_spacing_scale_are_declared():
    css = CSS.read_text(encoding="utf-8")
    assert "--chat-max-w:820px" in css  # P46-CHAT tighter column (was 760)
    assert ".chat-column{max-width:var(--chat-max-w)" in css
    # SG-0031 (D-P0X-2): the spacing scale is the 2px grid --space-N = N×2px
    # (old --space-1/2/3 = 4/8/12px are now --space-2/4/6).
    assert "--space-2:calc(4px*var(--u))" in css and "--space-4:calc(8px*var(--u))" in css and "--space-6:calc(12px*var(--u))" in css  # P51B89-C: ui-scale aware
    assert ".messages{display:flex; flex-direction:column; gap:var(--space-9)" in css  # P46-CHAT tighter rhythm
    assert ".msg-actions{display:flex; align-items:center; gap:var(--space-1); margin-top:var(--space-5)" in css


def test_message_actions_reveal_on_keyboard_focus_for_all_messages():
    css = CSS.read_text(encoding="utf-8")
    reveal = re.search(r"\.msg:hover \.msg-actions,\s*\n\.msg:focus-within \.msg-actions\{opacity:1;\}", css)
    assert reveal is not None, "focus-within reveal must cover every .msg, not just .msg.assistant"
    # The quiet styling that makes always-visible actions unobtrusive.
    assert ".msg-action-btn{" in css
    # P47-UI40: a coarse-pointer .msg-action-btn{min-height:44px}
    # block precedes the main rule — check every block, the quiet
    # colour must be in one of them.
    blocks = re.findall(r"\.msg-action-btn\{(.*?)\}", css, re.S)
    assert blocks
    assert any("color:var(--text-tertiary)" in b for b in blocks)
    # SG-0031 (D-P0X-1): 12px is the --text-meta token now.
    assert any("font-size:var(--text-meta)" in b for b in blocks)
