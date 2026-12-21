"""P51B77-C: b76 remaining measured defects closed (Chromium
before/after, real backend+sign-in).

Before: RTL assistant blockquote bar/padding stayed physical
left (border-left 2px, pad-left 14px, pad-right 0; nested
::before left -21px), bare button was UA grey rgb(239,239,239)
with 2px outset border, bare pre UA `monospace` (not
--font-mono), textarea resize:both, and 381-400px fine-pointer
mic/Send were 32/34px mismatched (between <=380 40px and
401-640 36px rules). After: logical quote (RTL 2px right +
14px right pad, LTR unchanged), bare button transparent/no
border (class rules win), pre token mono, textarea vertical,
381-400 fine mic=Send=36px (coarse 44px floor kept).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")


def test_blockquote_logical_both_layers():
    assert "border-inline-start: 3px solid" in CSS
    assert "border-inline-start:2px solid var(--border-strong)" in CSS
    assert "padding-inline:var(--space-7) 0;" in CSS
    assert "padding-inline-start: var(--space-9);" in CSS
    assert "padding-inline-start:var(--space-7);" in CSS
    assert "border-inline-start-color: var(--accent);" in CSS
    assert "inset-inline-start: -21px;" in CSS
    # No physical quote geometry left in either layer.
    assert "border-left: 3px solid var(--quote-border" not in CSS
    assert "border-left:2px solid var(--border-strong)" not in CSS
    assert "left: -21px;" not in CSS


def test_bare_element_ua_defaults():
    assert ("button{background:transparent;border:0;"
            "padding:var(--space-px) var(--space-3);}") in CSS
    assert "button{font:inherit; color:inherit; cursor:pointer;}" in CSS
    assert "pre{font-family:var(--font-mono);}" in CSS
    assert "pre{margin:0;}" in CSS  # earlier rule kept
    assert "textarea{resize:vertical;}" in CSS
    # Class surfaces still win by specificity.
    assert ".composer-textarea{" in CSS and "resize:none" in CSS


def test_mic_send_381_400_fine_pointer():
    assert ("@media (min-width:381px) and (max-width:400px) "
            "and (pointer:fine){") in CSS
    block = CSS[CSS.index("P51B77-C: 381-400px"):]
    assert ".composer-controls .icon-btn{width:36px;height:36px}" in block
    assert ".composer-controls .send-btn" in block
    assert "width:36px;height:36px" in block
    # Neighbour rules untouched: <=380 40px, coarse 44px floor.
    assert "@media (max-width:380px){" in CSS
    assert (".composer-controls .icon-btn,.composer-controls .send-btn"
            "{min-width:44px; min-height:44px;}") in CSS
