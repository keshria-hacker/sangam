"""FIX3-WB: white/black-box sweep defect — composer controls wrapped
to three rows (chat/ui area, fixed here and noted for the coordinator).

Black-box evidence (real server + Chromium, fresh/filled x
desktop/mobile): composer 152px desktop — over the P51 <150px compact
pin — because .composer-meta was flex-basis:100% and the Format
toggle (appended after it by format_toolbar.js) wrapped onto a third
controls row alone; mobile composer 222px, Send wrapped alone and
Format squeezed to a 14px sliver. Static pins here; measured heights
in the FIX3-WB sweep report.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def test_meta_line_shares_row_with_format_toggle():
    assert ".composer-meta{display:flex;align-items:center;gap:var(--space-3);flex:1 1 auto;min-width:0;" in CSS
    assert ".composer-controls>[data-format-toggle]{flex:none}" in CSS


def test_mobile_format_pill_keeps_its_label():
    # Q2 hides pill icons on phones; the later span-hide must not also
    # hide Format's label or the pill renders empty (14px sliver).
    assert ":not([data-format-toggle])>span{display:none}" in CSS


def test_mobile_model_selector_shrinks_so_send_stays_on_row():
    # FIX11-CHATBOX superseded flex:1 1 0 with a 110px basis (same
    # shrink intent, Send first-row right; 320px yields further).
    assert ".composer-controls .model-selector{order:-1;flex:1 1 110px;min-width:0;}" in CSS
    assert ".composer-controls .model-selector-btn{width:100%;}" in CSS
