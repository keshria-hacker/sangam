"""P51B57-C: bare canvas/iframe/audio leaked UA size default."""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "canvas,iframe{max-width:100%;}" in css
    assert "audio{max-width:100%;}" in css
    assert ".ds-frame{display:block; max-width:none;" in SURFACES  # preview widths still real
