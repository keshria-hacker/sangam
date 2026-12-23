"""P51B72-C: bare search/hgroup had no display/margin rule (UA
leak, probed); closed now. B69 comment shortened (reclaim)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "search,hgroup{display:block; margin:0;}" in css
    assert "object,embed{max-width:100%;}" in css
    assert "picture{max-width:100%;}" in css
