"""Lane F usability/cosmetic/accessibility sweep regressions.

Measured in real Chromium (desktop 1280 + phone 390 touch, main
surfaces in their real .tool-tab-body wrapper, welcome first-open):

- Knowledge empty-graph SVG line was 435px wide in a 348px box at
  390px, clipped on both sides.
- Colour-vision light palettes: meaning text on its soft tint fell
  below WCAG AA (deuteranopia/protanopia danger 4.16:1 measured on
  the Settings Reset button; tritanopia warning/info 4.09/3.89:1
  computed on soft over paper).
- Spreadsheet conditional icons hard-coded red/amber/green, so the
  colour-vision palettes could not reach them (same shape, colour
  was the only low/mid/high cue).
- Delete-account button sat disabled with no reason and a username
  mismatch said nothing; an empty username in the profile payload
  would have enabled it with password alone; every failure marked
  the password field invalid even when the server refused something
  else.
- Learn opened placeholder-only with no visible guidance.
"""
from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def _lum(hex_colour: str) -> float:
    rgb = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]

    def f(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2])


def _ratio(a: str, b: str) -> float:
    x, y = _lum(a) + 0.05, _lum(b) + 0.05
    return max(x, y) / min(x, y)


def _soft(hex_colour: str, bg: str, alpha: float = 0.14) -> str:
    fg = [int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]
    base = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
    mixed = [round(f * alpha + c * (1 - alpha))
             for f, c in zip(fg, base, strict=True)]
    return "#" + "".join(f"{component:02X}" for component in mixed)


def test_colour_vision_meaning_text_is_aa_on_soft_tints():
    tokens = _read("js/shared/theme_tokens.js")
    palettes = re.findall(
        r"(light|dark): \[('#[0-9A-Fa-f]{6}'(?:, '#[0-9A-Fa-f]{6}')*)\]",
        tokens)
    assert len(palettes) == 6, palettes
    grounds = {"light": "#F3EDE0", "dark": "#1C1A17"}
    for ground, row in palettes:
        for colour in re.findall(r"#[0-9A-Fa-f]{6}", row):
            bg = grounds[ground]
            assert _ratio(colour, bg) >= 4.5, (ground, colour, "on ground")
            assert _ratio(colour, _soft(colour, bg)) >= 4.5, (
                ground, colour, "on soft tint")


def test_knowledge_empty_graph_text_wraps_for_phones():
    knowledge = _read("js/features/knowledge/knowledge.js")
    assert "No knowledge yet — chat, upload files, or save memories." \
        not in knowledge
    assert '<tspan x="50%" dy="-0.4em">No knowledge yet</tspan>' in knowledge
    assert "Chat, upload files, or save memories.</tspan>" in knowledge


def test_spreadsheet_icons_use_meaning_tokens_not_fixed_red_green():
    sheet = _read("js/features/create/spreadsheet.js")
    assert "var(--danger,#c0392b)" in sheet
    assert "var(--warning,#d48806)" in sheet
    assert "var(--success,#2e7d32)" in sheet
    assert "at < 0.34 ? '#c0392b'" not in sheet


def test_delete_account_disabled_reason_and_field_truth():
    profile = _read("js/features/settings/preferences_section.js")
    assert "Enter your password and type your username to enable" in profile
    assert "The username does not match yet" in profile
    # Empty username must never enable the button on password alone.
    assert "const ready = Boolean(username && deletePw.value" in profile
    # Only the refused field is marked invalid.
    assert "if (err.status === 401) markInvalid(deletePw);" in profile
    assert "else if (err.status === 422) markInvalid(deleteConfirm);" \
        in profile
    # The error status is written after syncDeleteBtn so the hint
    # cannot overwrite the failure message.
    catch = profile.split("Account not deleted: ${err.message}")[0]
    assert catch.rindex("syncDeleteBtn();") > catch.rindex("catch (err)")


def test_learn_empty_state_has_visible_guidance():
    learn = _read("js/features/learn/learn.js")
    assert "Type what you want to learn" in learn
    assert "then press Start lesson" in learn
