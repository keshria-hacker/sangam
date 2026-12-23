"""P51B69-C: bare object/embed could overflow (no max-width rule,
probed); closed now. B68 comment shortened (reclaim), field rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "object,embed{max-width:100%;}" in css
    assert "input,select,textarea{font:inherit; color:inherit;}" in css
