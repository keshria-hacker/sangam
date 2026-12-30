"""P51B68-C: bare input/select/textarea kept UA font-size
(font-family only); font:inherit now. B67 comment shortened
(reclaim), button rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "input,select,textarea{font:inherit; color:inherit;}" in css
    assert "button{font:inherit; color:inherit; cursor:pointer;}" in css
