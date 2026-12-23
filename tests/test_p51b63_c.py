"""P51B63-C: bare s/del kept UA line-through, ins UA underline;
reset now. B62 comment shortened (first-load reclaim), u rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "s,del,ins{text-decoration:none;}" in css
    assert "u{text-decoration:none;}" in css
    assert "dfn,var{font-style:normal;}" in css
