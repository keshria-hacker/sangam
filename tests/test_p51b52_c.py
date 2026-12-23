"""P51B52-C: bare ul/ol/code/kbd/table leaked browser defaults
(1em list margins, UA monospace, 2px table border-spacing)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    for kept in ("ul,ol{margin:0;}",
                 "code,kbd{font-family:var(--font-mono);}",
                 "table{border-collapse:collapse;}",
                 ".assistant-response ul,",
                 ".assistant-response table {"):
        assert kept in css,kept
