"""P51B74-C: bare ruby/rt/rp had no font rule (UA leak,
probed); closed now. B63 comment shortened (reclaim)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "ruby,rt,rp{font:inherit;}" in css
    assert "bdi,bdo{unicode-bidi:isolate;}" in css
    assert "search,hgroup{display:block; margin:0;}" in css
