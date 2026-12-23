"""P51B64-C: bare b/strong kept UA bolder, i/em UA italic;
reset to theme voice now. B63 comment shortened (reclaim), s rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "b,strong{font-weight:600;}" in css
    assert "i,em{font-style:normal;}" in css
    assert "s,del,ins{text-decoration:none;}" in css
