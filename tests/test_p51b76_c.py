"""P51B76-C: measured UA leaks closed (Chromium probe before/after).

Before: bare ul/ol padding-inline-start was the UA 40px at every
density (assistant lists use token --space-12: 18/24/32px), bare
iframe had a 2px inset UA border, confirm-dialog backdrop was
rgba(0,0,0,0.1) while file-preview/compare dialogs use 0.55, and
RTL assistant lists got 40px right (UA inline-start) + 24px left
(physical padding-left). After: token indent, no iframe border,
one backdrop (class rules still win), logical list padding.
B49-B58 comments shortened (first-load reclaim, rules kept).
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")


def test_bare_list_token_indent():
    assert "ul,ol{padding-inline-start:var(--space-12);}" in CSS
    assert "ul,ol{margin:0;}" in CSS  # B52 rule kept


def test_iframe_border_and_dialog_backdrop():
    assert "iframe{border:0;}" in CSS
    assert "canvas,iframe{max-width:100%;}" in CSS  # B57 kept
    assert "dialog::backdrop{background:rgba(0,0,0,.55);}" in CSS
    # Surface backdrops still present and win by specificity.
    assert ".file-preview-dialog::backdrop" in SURFACES
    assert ".devices-confirm-dialog::backdrop" in SURFACES


def test_assistant_list_logical_padding():
    assert "padding-inline-start: var(--space-12);" in CSS
    assert "padding-inline-start: var(--space-10);" in CSS
    assert "padding-left: var(--space-12);" not in CSS
