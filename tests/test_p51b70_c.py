"""P51B70-C: bare option/optgroup had no font rule (UA dropdown
font leak, probed); closed now. B69 comment shortened (reclaim),
object/embed rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "option,optgroup{font:inherit; color:inherit;}" in css
    assert "object,embed{max-width:100%;}" in css
