"""P51B55-C: bare progress leaked UA width/accent default."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "progress{accent-color:var(--accent); max-width:100%;}" in css
