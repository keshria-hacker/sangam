"""SWARM-F measured premium design/customization pins.

Rendered probe (headless Chromium, static frontend, widths
320/360/390/768/1024/1280/1920): no horizontal overflow, no
<24px targets, no <11px text; CLS 0.014-0.030 (0.14 at 1920,
font/surface settle behind the auth overlay). Defects found and
fixed here, all token/geometry level, identity unchanged:

- OLED inherited warm-brown dark steps (hover #302B23, active
  #353027, input #2A2620, bubble #363026, warm borders) on pure
  black; disabled text measured 2.74:1 on the active ground.
- High-contrast inherited dark glass/composer/code grounds and
  semantic colours at 4.6-5.7:1 on hover/active.
- prefers-contrast:more made every hairline full ink (wireframe)
  while field boundaries (--border-control) were not strengthened.
- Disabled text 3.21:1 (light active) / 2.74:1 (dark active).
- Welcome language <select> overflowed 11px past a 320px viewport
  at 1.5x interface size (flex item without min-width:0).
- No text-size-adjust: iOS Safari landscape auto-inflates text.
"""
from __future__ import annotations

import re
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1]
       / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def _block(marker: str) -> dict[str, str]:
    start = CSS.index(marker)
    open_brace = CSS.index("{", start)
    depth = 0
    for i in range(open_brace, len(CSS)):
        depth += (CSS[i] == "{") - (CSS[i] == "}")
        if depth == 0:
            body = CSS[open_brace + 1:i]
            break
    return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body))


def _lum(hex_color: str) -> float:
    h = hex_color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
           for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(fg: str, bg: str) -> float:
    hi, lo = sorted((_lum(fg), _lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_oled_is_neutral_true_black_not_warm_brown():
    oled = _block(':root[data-theme="oled"]{--bg-base:#000')
    for token in ("--bg-hover", "--bg-active", "--input-bg",
                  "--user-bubble", "--border", "--border-soft",
                  "--border-strong", "--border-control"):
        value = oled[token].strip().lstrip("#")
        assert value[0:2] == value[2:4] == value[4:6], (token, value)
    # Secondary + disabled stay readable on the lightest OLED ground.
    assert _ratio("#B4AA97", oled["--bg-active"]) >= 7.0
    assert _ratio(oled["--text-disabled"], oled["--bg-active"]) >= 4.2
    assert _ratio(oled["--border-control"], "#000") >= 3.0


def test_high_contrast_semantic_and_grounds_are_its_own():
    hc = _block(":root[data-high-contrast]{")
    for token in ("--success", "--danger", "--warning", "--info",
                  "--reasoning"):
        assert _ratio(hc[token], hc["--bg-active"]) >= 7.0, token
    assert hc["--composer-bg"].strip() == "#101010"
    assert hc["--code-block-bg"].strip() == "#000"
    assert "10,10,10" in hc["--glass-bg"]


def test_disabled_text_clears_3_to_1_on_active_ground():
    light = _block('[data-theme="light"]')
    dark = _block('[data-theme="dark"]')
    assert _ratio(light["--text-disabled"], light["--bg-active"]) >= 3.5
    assert _ratio(dark["--text-disabled"], dark["--bg-active"]) >= 3.0
    # Still visibly quieter than secondary text (hierarchy kept).
    assert _ratio(light["--text-disabled"], light["--bg-base"]) < \
        _ratio(light["--text-secondary"], light["--bg-base"])


def test_prefers_contrast_strengthens_fields_not_wireframe():
    block = CSS[CSS.index("@media (prefers-contrast: more)"):]
    block = block[:block.index("\n}\n")]
    assert "--border-control: currentColor" in block
    assert "--border-soft: color-mix(in srgb,currentColor 65%,transparent)" \
        in block


def test_welcome_language_select_cannot_overflow():
    assert ".auth-welcome-langrow select{flex:1;min-width:0;" in CSS


def test_text_size_adjust_pinned():
    assert "-webkit-text-size-adjust:100%;text-size-adjust:100%" in CSS
