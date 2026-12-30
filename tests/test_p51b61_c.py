"""P51B61-C: bare abbr kept UA dotted underline, cite UA
italic, q UA quotes; reset now. B60 comment shortened
(first-load reclaim), menu rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "abbr{text-decoration:none;}" in css
    assert "cite{font-style:normal;}" in css
    assert "q{quotes:none;}" in css
    assert "menu,dir{margin:0; padding-inline-start:0;}" in css
