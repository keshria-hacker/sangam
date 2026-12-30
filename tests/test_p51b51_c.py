"""P51B51-C: bare legend/summary/pre leaked browser defaults
(2px legend padding, no summary pointer, 1em pre margins)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    for kept in ("legend{padding:0;}","summary{cursor:pointer;}",
                 "pre{margin:0;}",".tool-tab-body legend{",
                 ".code-block pre{margin:0;"):
        assert kept in css,kept
