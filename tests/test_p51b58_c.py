"""P51B58-C: bare svg leaked UA intrinsic size; old C
comments shortened (first-load reclaim), rules kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "svg{max-width:100%;}" in css
    for rule in ("canvas,iframe{max-width:100%;}","audio{max-width:100%;}",
                 "img,video{max-width:100%; height:auto;}","mark{",
                 "progress{accent-color:var(--accent); max-width:100%;}"):
        assert rule in css,rule
