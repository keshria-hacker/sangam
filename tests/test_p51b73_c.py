"""P51B73-C: bare bdi/bdo had no unicode-bidi rule (UA leak,
probed); closed now. B68 comment shortened (reclaim)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "bdi,bdo{unicode-bidi:isolate;}" in css
    assert "search,hgroup{display:block; margin:0;}" in css
    assert "picture{max-width:100%;}" in css
