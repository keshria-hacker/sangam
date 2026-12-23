"""P51B71-C: bare picture had no max-width rule (UA overflow leak,
probed); closed now. B70 comment shortened (reclaim), rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "picture{max-width:100%;}" in css
    assert "option,optgroup{font:inherit; color:inherit;}" in css
