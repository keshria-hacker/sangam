"""P51B75-C: bare figcaption had no margin rule (UA leak,
probed); closed now. B64 comment shortened (reclaim)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "figcaption{margin:0;}" in css
    assert "ruby,rt,rp{font:inherit;}" in css
    assert "bdi,bdo{unicode-bidi:isolate;}" in css
