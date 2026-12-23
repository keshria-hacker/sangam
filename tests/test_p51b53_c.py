"""P51B53-C: bare caption/th/td leaked browser defaults
(centred caption/header, bold header, 1px cell padding)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    for kept in ("caption{text-align:start;}",
                 "th,td{padding:0; text-align:start;}",
                 ".assistant-response th, .assistant-response td {",
                 ".response-bar-chart caption{"):
        assert kept in css,kept
