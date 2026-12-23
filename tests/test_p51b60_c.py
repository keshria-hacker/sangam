"""P51B60-C: bare menu/dir kept UA margin/40px indent,
address kept UA italic; reset now. B59 comment shortened
(first-load reclaim), meter rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "menu,dir{margin:0; padding-inline-start:0;}" in css
    assert "address{font-style:normal;}" in css
    assert "meter{accent-color:var(--accent); max-width:100%;}" in css
