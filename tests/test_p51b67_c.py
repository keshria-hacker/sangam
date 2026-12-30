"""P51B67-C: bare button kept UA font-size (font-family only);
font:inherit now. B66 comment shortened (reclaim), fieldset kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "button{font:inherit; color:inherit; cursor:pointer;}" in css
    assert "fieldset{min-inline-size:0; border:0; margin:0; padding:0;}" in css
